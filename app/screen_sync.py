"""局域网同步面板：本机身份、配对码、扫描、逐个同步。

数据流都走 `lan_sync`：
- 接收端开着，别的机器拿配对码推过来
- 这边点「同步」，把本机那份推过去，对方并完把结果推回来，这边再并一次
两边跑的是同一套合并口径，所以不管谁发起，最后落到同一个样子。
"""

from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import QRect, Qt, QThread, Signal
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

from lan_sync import (PORT, SyncServer, device_name, discover, local_ip,
                      merge_payloads, merge_report, new_code, parse_ts,
                      same_content, sync_once)
from ui_theme import (
    C_DANGER,
    C_EDGE_LO,
    C_GLOW,
    C_GLOW_RED,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    C_WARN,
    font_ui,
    paint_btn,
    paint_glow_line,
    paint_inset,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

W, H = 760, 1340

PANEL_TOP = 132
PANEL_W = 664
PAD = 28
ROW_H = 76
ROW_GAP = 8
VISIBLE = 4
GAP_BLOCK = 24          # 段间统一 24px
CARD_TOP_REL = 96
CARD_H = 156
RECV_H = AUTO_H = 46
SCAN_H = 52
RECV_TOP_REL = CARD_TOP_REL + CARD_H + GAP_BLOCK
AUTO_TOP_REL = RECV_TOP_REL + RECV_H + GAP_BLOCK
SCAN_TOP_REL = AUTO_TOP_REL + AUTO_H + GAP_BLOCK
LIST_TOP_REL = SCAN_TOP_REL + SCAN_H + GAP_BLOCK
FOOTER_H = 46
FOOTER_PAD = 16


class _Edit(QLineEdit):
    """透明输入框：底色边框交给自绘槽。"""

    def __init__(self, parent: QWidget, placeholder: str):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setStyleSheet(
            "QLineEdit{background:transparent;border:none;color:#E6E8EB;"
            "selection-background-color:#2E7D5B;selection-color:#F2FFF8;"
            "padding:0 12px;}"
        )
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#6B7280"))
        self.setPalette(pal)
        self.setFont(font_ui(16, 600))


def _ago(ts: float) -> str:
    if not ts:
        return "还没同步过"
    delta = max(0.0, time.time() - ts)
    if delta < 60:
        return "刚刚"
    if delta < 3600:
        return f"{int(delta // 60)} 分钟前"
    if delta < 86400:
        return f"{int(delta // 3600)} 小时前"
    return f"{int(delta // 86400)} 天前"


class _Scan(QThread):
    """扫描放线程里，别把界面卡住两秒。"""

    done = Signal(list)

    def __init__(self, parent=None, timeout: float = 2.0, port: int = PORT):
        super().__init__(parent)
        self._timeout = timeout
        self._port = port

    def run(self) -> None:
        try:
            self.done.emit(discover(self._timeout, self._port))
        except Exception:                        # noqa: BLE001
            self.done.emit([])


class _Sync(QThread):
    done = Signal(dict)

    def __init__(self, host: str, port: int, code: str, payload: dict,
                 name: str, parent=None):
        super().__init__(parent)
        self._host = host
        self._port = port
        self._code = code
        self._payload = payload
        self._name = name

    def run(self) -> None:
        try:
            theirs, stats, err = sync_once(self._host, self._port, self._code,
                                           self._payload, name=self._name)
        except Exception as exc:                 # noqa: BLE001
            theirs, stats, err = None, {}, f"同步出错：{exc}"
        self.done.emit({"theirs": theirs, "stats": stats, "err": err,
                        "host": self._host})


class SyncPanel(QWidget):
    closed = Signal()
    changed = Signal(dict)          # 库内容变了（同步合并后）
    attempted = Signal(dict)        # 一次同步的结局：{"ok": bool, ...}，自动同步靠它退避

    def __init__(self, vault=None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._vault = vault
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._server: Optional[SyncServer] = None
        self._scan_thread: Optional[_Scan] = None
        self._sync_thread: Optional[_Sync] = None
        self._devices: list[dict] = []
        self._seen: dict[str, float] = {}
        self._show_code = False
        self._busy = ""
        self._msg = ""
        self._msg_kind = "ok"
        self._ip = local_ip()
        self._scroll = 0
        self._btn = BtnLayer()
        self.setMouseTracking(True)
        self._manual = _Edit(self, "对方的 IP，例如 192.168.1.23")
        self._manual.setGeometry(0, 0, 10, 10)
        self._manual.returnPressed.connect(self._add_manual)
        self._restore_last()

    # ---------------------------------------------------------------- 配置
    def _cfg(self) -> dict:
        data = getattr(self._vault, "data", None)
        if not isinstance(data, dict):
            # 锁着的时候给一份只读默认，别往一个临时 dict 里写配对码：
            # 写进去就丢，下次再生成一个新的，界面上会显示一个根本不存在的码。
            return {"code": "", "name": device_name(), "port": PORT,
                    "auto": False, "last": {}}
        cfg = data.setdefault("settings", {}).setdefault("lanSync", {})
        if not cfg.get("code"):
            cfg["code"] = new_code()
        if not cfg.get("name"):
            cfg["name"] = device_name()
        cfg.setdefault("port", PORT)
        cfg.setdefault("auto", False)
        cfg.setdefault("last", {})
        return cfg

    def _save_cfg(self) -> None:
        try:
            self._vault.save()
        except Exception:                        # noqa: BLE001
            pass

    def code(self) -> str:
        return str(self._cfg().get("code") or "")

    def display_name(self) -> str:
        return str(self._cfg().get("name") or device_name())

    def _port(self) -> int:
        return int(self._cfg().get("port") or PORT)

    def addr(self) -> str:
        return f"{self._ip}:{self._port()}"

    # ---------------------------------------------------------------- 上次那台
    def _restore_last(self) -> None:
        """上次同步过的机器存档，重启后还在列表里、还带着时间。"""
        last = self._cfg().get("last") or {}
        ip = str(last.get("ip") or "")
        if not ip:
            return
        self._devices = [{"ip": ip, "port": int(last.get("port") or PORT),
                          "name": str(last.get("name") or ip)}]
        try:
            from datetime import datetime

            self._seen[ip] = datetime.fromisoformat(str(last.get("at"))).timestamp()
        except Exception:                        # noqa: BLE001
            pass

    def last_target(self) -> Optional[dict]:
        last = self._cfg().get("last") or {}
        if not last.get("ip"):
            return None
        return {"ip": str(last["ip"]), "port": int(last.get("port") or PORT),
                "name": str(last.get("name") or last["ip"])}

    def auto_on(self) -> bool:
        return bool(self._cfg().get("auto"))

    def set_auto(self, on: bool) -> tuple[bool, str]:
        cfg = self._cfg()
        cfg["auto"] = bool(on)
        self._save_cfg()
        if on:
            tgt = self.last_target()
            if tgt is None:
                return True, "开了，但还没配过对——先同步一台"
            return True, f"开了：库一改就推给 {tgt['name']}"
        return True, "关了：只有你点同步才推"

    def note_synced(self, dev: dict, stats: dict) -> None:
        """把"这台刚对过"写进库，重启后还在。

        但同一台、内容也没变的连续同步（自动同步每 8 秒一轮）不该每次重写整库：
        一分钟内只更新内存里的时间，不落盘。以前每轮都 save，
        库文件 mtime 一直前进，等于凭空制造"库变了"。
        """
        from pwm.format import now_iso

        cfg = self._cfg()
        prev = dict(cfg.get("last") or {})
        ip = str(dev.get("ip"))
        port = int(dev.get("port") or PORT)
        name = str(dev.get("name") or ip)
        same = (str(prev.get("ip")) == ip
                and int(prev.get("port") or 0) == port
                and str(prev.get("name")) == name)
        cfg["last"] = {"ip": ip, "port": port, "name": name, "at": now_iso()}
        if same:
            ts = parse_ts(prev.get("at"))
            if ts is not None and (time.time() - ts) < 60:
                return                    # 内存里已经更新，别为记个时间重写整库
        self._save_cfg()

    # ---------------------------------------------------------------- 服务
    def server_running(self) -> bool:
        return self._server is not None and self._server.running

    def toggle_server(self, on: Optional[bool] = None) -> tuple[bool, str]:
        want = (not self.server_running()) if on is None else bool(on)
        if not want:
            self.stop_server()
            try:
                self._vault.audit("lan", "server", "off")
            except Exception:                    # noqa: BLE001
                pass
            return True, "已经不再接收别的机器"
        if self._vault is None or not getattr(self._vault, "unlocked", False):
            return False, "先解锁再开接收"
        port = self._port()
        srv = SyncServer(
            self.code(),
            get_payload=lambda: dict(self._vault.data or {}),
            apply_payload=self._apply_from_lan,
            name=self.display_name(),
            port=port,
        )
        try:
            srv.start()
        except OSError as exc:
            return False, f"端口 {port} 起不来：{exc}"
        self._server = srv
        try:
            self._vault.audit("lan", "server", "on", detail=f"port={port}")
        except Exception:                        # noqa: BLE001
            pass
        return True, f"已在 {self._ip}:{port} 等别的机器来同步"

    def stop_server(self) -> None:
        if self._server is not None:
            self._server.stop()
            self._server = None

    def _apply_from_lan(self, merged: dict, stats: dict) -> bool:
        """别的机器推过来时，把合并结果落到库里。跑在服务线程上，别碰界面。

        返回 False = 这一包没进库（锁着 / 落盘失败），服务端要如实告诉对端，
        不能让人家以为同步成功了。内容没变就不写盘——每次写盘都换 IV，
        两边会互相把对方当"有新改动"而无限对推。

        持库锁再并一次：merged 是服务端拿较早快照算出来的，中间界面可能刚
        新增了几条，直接 data.update(merged) 会把它们整段冲掉（实测丢条目）。
        """
        if self._vault is None or not getattr(self._vault, "unlocked", False):
            return False
        try:
            with self._vault._lock:
                cur = dict(self._vault.data or {})
                final, stats2 = merge_payloads(cur, merged)
                if same_content(cur, final):
                    self.changed.emit(dict(stats))
                    return True
                self._vault.data.update(final)
                self._vault.save()
                self._vault.audit("lan", "merge", "ok", detail=merge_report(stats2))
        except Exception:                        # noqa: BLE001
            return False
        self.changed.emit(dict(stats))
        return True

    # ---------------------------------------------------------------- 扫描/同步
    def scan(self) -> None:
        if self._scan_thread is not None and self._scan_thread.isRunning():
            return
        self._busy = "scan"
        self._msg = "正在喊话…"
        self._msg_kind = "warn"
        self.update()
        th = _Scan(self, 2.0, self._port())
        th.done.connect(self._scan_done)
        self._scan_thread = th
        th.start()

    def _scan_done(self, found: list) -> None:
        self._busy = ""
        mine = {self._ip, "127.0.0.1", "127.0.1.1"}
        self._devices = [d for d in found if d.get("ip") not in mine]
        self._scroll = 0
        if self._devices:
            self._msg = f"找到 {len(self._devices)} 台"
            self._msg_kind = "ok"
        else:
            self._msg = "没扫到。确认对方也在这个界面、并开了「接收」"
            self._msg_kind = "warn"
        self.update()

    def add_manual(self, host: str) -> tuple[bool, str]:
        """手动加一台：填 IP 就行，端口用默认的。"""
        host = str(host or "").strip()
        if not host:
            return False, "先填对方 IP"
        if any(d["ip"] == host for d in self._devices):
            return False, "这台已经在列表里了"
        self._devices.append({"ip": host, "port": self._port(),
                              "name": host})
        self.update()
        return True, f"加了 {host}"

    def sync_with(self, index: int) -> None:
        if self._busy:
            return
        if not (0 <= index < len(self._devices)):
            return
        dev = self._devices[index]
        if self._vault is None or not getattr(self._vault, "unlocked", False):
            self._say("先解锁再同步", "err")
            return
        self._busy = "sync"
        self._msg = f"正在和 {dev['name']} 对…"
        self._msg_kind = "warn"
        self.update()
        th = _Sync(dev["ip"], int(dev["port"]), self.code(),
                   dict(self._vault.data or {}), self.display_name(), self)
        th.done.connect(self._sync_done)
        self._sync_thread = th
        th.start()

    def _sync_done(self, result: dict) -> None:
        self._busy = ""
        err = str(result.get("err") or "")
        host = result.get("host")
        if err or not isinstance(result.get("theirs"), dict):
            msg = err or "对方没给回数据"
            self._say(msg, "err")
            self.attempted.emit({"ok": False, "err": msg, "host": host})
            return
        # 锁了库再收回包：以前这里 None.update(...) 直接抛，attempted 一次都不发，
        # 自动同步的退避与提醒全跟着失效。
        if self._vault is None or not getattr(self._vault, "unlocked", False):
            self._say("这边已锁定，这次同步没落到库里", "err")
            self.attempted.emit({"ok": False, "err": "库已锁定", "host": host})
            return
        theirs = result["theirs"]
        stats = result.get("stats") or {}
        try:
            merged, local_stats = merge_payloads(dict(self._vault.data or {}), theirs)
            if not same_content(self._vault.data or {}, merged):
                self._vault.data.update(merged)
                self._vault.save()
                self._vault.audit("lan", "merge", "ok", detail=merge_report(local_stats))
        except Exception as exc:                 # noqa: BLE001
            self._say(f"合并失败：{exc}", "err")
            self.attempted.emit({"ok": False, "err": f"合并失败：{exc}", "host": host})
            return
        self._seen[str(host)] = time.time()
        total = dict(stats)
        for key in ("added", "updated", "deleted"):
            total[key] = max(int(stats.get(key) or 0), int(local_stats.get(key) or 0))
        dev = next((d for d in self._devices if d["ip"] == host),
                   {"ip": host, "port": PORT, "name": host})
        self.note_synced(dev, total)
        self._say(merge_report(total), "ok")
        self.attempted.emit({"ok": True, "stats": total, "host": host})
        self.changed.emit(total)

    def _say(self, msg: str, kind: str = "ok") -> None:
        self._msg = msg
        self._msg_kind = kind
        self.update()

    # ---------------------------------------------------------------- 几何
    @property
    def CARD(self) -> QRect:
        return QRect(self.PANEL.left() + PAD, self.PANEL.top() + CARD_TOP_REL,
                     self.PANEL.width() - PAD * 2, CARD_H)

    @property
    def RECV_TOP(self) -> int:
        """接收块顶：身份卡底 + 24（相对面板顶，纯常量链）。"""
        return RECV_TOP_REL

    @property
    def AUTO_TOP(self) -> int:
        return AUTO_TOP_REL

    @property
    def SCAN_TOP(self) -> int:
        return SCAN_TOP_REL

    @property
    def LIST_TOP(self) -> int:
        return LIST_TOP_REL

    @property
    def PANEL(self) -> QRect:
        """面板高度跟着设备行数长：顶边钉住；槽底 → 页脚 16 + 页脚键 46 + 底边 16。"""
        slot_bottom_rel = self.MSG_Y - PANEL_TOP + 66 + 50
        h = slot_bottom_rel + GAP_BLOCK + FOOTER_H + FOOTER_PAD
        return QRect(48, PANEL_TOP, PANEL_W, h)

    def _row_rect(self, i: int) -> QRect:
        return QRect(self.PANEL.left() + PAD, self.PANEL.top() + self.LIST_TOP + i * (ROW_H + ROW_GAP),
                     self.PANEL.width() - PAD * 2, ROW_H)

    def _sync_rect(self, i: int) -> QRect:
        r = self._row_rect(i)
        return QRect(r.right() - 12 - 104, r.top() + 18, 104, 40)

    @property
    def RECV_BTN(self) -> QRect:
        return QRect(self.PANEL.right() - PAD - 176, self.PANEL.top() + self.RECV_TOP, 176, RECV_H)

    @property
    def AUTO_BTN(self) -> QRect:
        return QRect(self.PANEL.right() - PAD - 176, self.PANEL.top() + self.AUTO_TOP, 176, AUTO_H)

    @property
    def SCAN_BTN(self) -> QRect:
        return QRect(self.PANEL.left() + PAD, self.PANEL.top() + self.SCAN_TOP, 200, SCAN_H)

    @property
    def CODE_BTN(self) -> QRect:
        r = self.CARD
        return QRect(r.right() - 96, r.top() + 100, 84, 34)

    @property
    def CLOSE_BTN(self) -> QRect:
        return QRect(self.PANEL.right() - PAD - 190,
                     self.PANEL.bottom() - FOOTER_PAD - FOOTER_H, 190, FOOTER_H)

    @property
    def MSG_Y(self) -> int:
        """提示行贴着实际有几行设备走，段间 24px；空态给文案块留高度。"""
        n = max(0, min(VISIBLE, len(self._devices)))
        if n:
            rows_end = self.LIST_TOP + n * ROW_H + (n - 1) * ROW_GAP
        else:
            rows_end = self.LIST_TOP + 40      # 空态文案块高 40
        return PANEL_TOP + rows_end + GAP_BLOCK

    @property
    def MANUAL_SLOT(self) -> QRect:
        return QRect(self.PANEL.left() + PAD, self.MSG_Y + 66, 356, 50)

    @property
    def ADD_BTN(self) -> QRect:
        return QRect(self.MANUAL_SLOT.right() + 12, self.MSG_Y + 66, 116, 50)

    def _add_manual(self) -> None:
        ok, msg = self.add_manual(self._manual.text())
        if ok:
            self._manual.clear()
            self._manual.clearFocus()
        self._say(msg, "ok" if ok else "err")

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._place_manual()

    def _place_manual(self) -> None:
        r = self.MANUAL_SLOT
        g = QRect(r.left() + 12, r.top() + 6, r.width() - 24, r.height() - 12)
        if self._manual.geometry() != g:
            self._manual.setGeometry(g)

    def _hit_row(self, pos) -> int:
        for i in range(min(VISIBLE, len(self._devices) - self._scroll)):
            if self._row_rect(i).contains(pos):
                return i
        return -1

    def _max_scroll(self) -> int:
        return max(0, len(self._devices) - VISIBLE)

    def _register_buttons(self) -> None:
        self._btn.clear()
        self._btn.add("close", self.CLOSE_BTN)
        self._btn.add("code", self.CODE_BTN)
        self._btn.add("recv", self.RECV_BTN)
        self._btn.add("auto", self.AUTO_BTN)
        self._btn.add("scan", self.SCAN_BTN)
        self._btn.add("add", self.ADD_BTN)
        for i in range(min(VISIBLE, len(self._devices) - self._scroll)):
            self._btn.add(f"sync:{i}", self._sync_rect(i))

    # ---------------------------------------------------------------- 事件
    def mouseMoveEvent(self, e) -> None:
        if self._btn.hot(e.position().toPoint()):
            self.update()

    def leaveEvent(self, e) -> None:
        if self._btn.leave():
            self.update()

    def mousePressEvent(self, e) -> None:
        p = e.position().toPoint()
        key = self._btn.press(p)
        if key is None:
            if not self.PANEL.contains(p):
                self.closed.emit()
            return
        if key == "close":
            self.closed.emit()
            return
        if key == "code":
            self._show_code = not self._show_code
            self.update()
            return
        if key == "recv":
            ok, msg = self.toggle_server()
            self._say(msg, "ok" if ok else "err")
            return
        if key == "scan":
            self.scan()
            return
        if key == "auto":
            ok, msg = self.set_auto(not self.auto_on())
            self._say(msg, "ok" if ok else "err")
            return
        if key == "add":
            self._add_manual()
            return
        if key.startswith("sync:"):
            i = int(key.split(":", 1)[1])
            self.sync_with(self._scroll + i)

    def wheelEvent(self, e) -> None:
        step = -1 if e.angleDelta().y() > 0 else 1
        self._scroll = max(0, min(self._max_scroll(), self._scroll + step))
        self.update()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.closed.emit()
        elif e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if e.key() == Qt.Key.Key_Down else -1
            self._scroll = max(0, min(self._max_scroll(), self._scroll + step))
            self.update()

    # ---------------------------------------------------------------- 绘制
    def paintEvent(self, e) -> None:
        self._place_manual()          # 列表行数变了，输入框跟着挪
        self._register_buttons()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 240))
        paint_vignette(p, self.rect(), strength=120)
        paint_panel(p, self.PANEL, radius=3, base_hex="#1A1D22")

        left = self.PANEL.left() + PAD
        p.setFont(font_ui(23, 700))
        p.setPen(C_TEXT)
        p.drawText(QRect(left, self.PANEL.top() + 34,
                         self.PANEL.width() - PAD * 2, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "局域网同步")
        p.setFont(font_ui(15, 400))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(left, self.PANEL.top() + 66,
                         self.PANEL.width() - PAD * 2, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "只在同一个路由器里传，抓包也只是密文")

        # 页头下双线：上 #33383F 1px，下 #070909 1px
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(left, self.PANEL.top() + 96, self.PANEL.right() - PAD,
                   self.PANEL.top() + 96)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawLine(left, self.PANEL.top() + 97, self.PANEL.right() - PAD,
                   self.PANEL.top() + 97)

        # 本机身份卡
        card = self.CARD
        paint_inset(p, card, depth=3, radius=3)
        p.setFont(font_ui(11, 700))
        p.setPen(C_TEXT_OFF)
        p.drawText(card.left() + 16, card.top() + 26, "这台机器")
        p.setFont(font_ui(19, 800))
        p.setPen(C_TEXT)
        p.drawText(QRect(card.left() + 16, card.top() + 32, card.width() - 32, 30),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self.display_name())

        p.setFont(font_ui(13))
        p.setPen(C_TEXT_DIM)
        p.drawText(card.left() + 16, card.top() + 88, self.addr())

        code = self.code()
        shown = code if self._show_code else "••••-••••-••••"
        p.setFont(font_ui(16, 700))
        p.setPen(C_GLOW if self._show_code else C_TEXT_DIM)
        p.drawText(QRect(card.left() + 16, card.top() + 100, card.width() - 140, 32),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"配对码 {shown}")

        b = self.CODE_BTN
        paint_btn(p, b, "收起" if self._show_code else "显示",
                  text_color=C_TEXT_DIM, font=font_ui(13, 700),
                  state=self._btn.state("code"))

        # 接收开关
        top = self.PANEL.top() + self.RECV_TOP
        p.setFont(font_ui(17, 700))
        p.setPen(C_TEXT)
        p.drawText(left, top + 30, "接收其它机器")
        p.setFont(font_ui(12))
        p.setPen(C_TEXT_OFF)
        p.drawText(left, top + 52,
                   "开着：别的机器现在能连过来"
                   if self.server_running() else
                   f"占 {self._port()} · 首次会弹一次防火墙，点「允许」")

        on = self.server_running()
        rb = self.RECV_BTN
        paint_btn(p, rb, "已开启 · 关掉" if on else "打开",
                  accent=on, text_color=C_GLOW if on else C_TEXT_DIM,
                  font=font_ui(16, 700), state=self._btn.state("recv"))

        # 自动同步
        at = self.PANEL.top() + self.AUTO_TOP
        auto = self.auto_on()
        p.setFont(font_ui(17, 700))
        p.setPen(C_TEXT)
        p.drawText(left, at + 30, "自动同步")
        p.setFont(font_ui(12))
        p.setPen(C_TEXT_OFF)
        tgt = self.last_target()
        p.drawText(left, at + 52,
                   f"库一改就推给 {tgt['name']}" if auto and tgt else
                   "关着：只有你点「同步」才推" if not auto else
                   "开着：还没配过对，先同步一台")

        ab2 = self.AUTO_BTN
        paint_btn(p, ab2, "开着 · 关掉" if auto else "打开",
                  accent=auto, text_color=C_GLOW if auto else C_TEXT_DIM,
                  font=font_ui(16, 700), state=self._btn.state("auto"))

        # 扫描
        sb = self.SCAN_BTN
        paint_btn(p, sb, "正在扫描…" if self._busy == "scan" else "扫描局域网",
                  accent=True, text_color=C_GLOW, font=font_ui(16, 700),
                  state=self._btn.state("scan"))

        p.setFont(font_ui(12))
        p.setPen(C_TEXT_OFF)
        p.drawText(QRect(sb.right() + 16, sb.top(), 260, sb.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{len(self._devices)} 台在列表里" if self._devices else "还没找到别的机器")

        # 设备列表
        if not self._devices:
            p.setFont(font_ui(15, 600))
            p.setPen(C_TEXT_DIM)
            p.drawText(QRect(self.PANEL.left(), self.PANEL.top() + self.LIST_TOP + 16, self.PANEL.width(), 40),
                       Qt.AlignmentFlag.AlignCenter,
                       "对方也打开这个面板、开着「接收」，再点扫描")
        else:
            for i in range(min(VISIBLE, len(self._devices) - self._scroll)):
                self._paint_row(p, i, self._devices[self._scroll + i])

        # 提示行
        if self._msg:
            p.setFont(font_ui(13, 700))
            p.setPen({"err": C_GLOW_RED, "warn": C_WARN}.get(self._msg_kind, C_GLOW))
            p.drawText(QRect(left, self.MSG_Y, self.PANEL.width() - PAD * 2, 26),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._msg)

        # 手动加一台
        p.setFont(font_ui(12))
        p.setPen(C_TEXT_OFF)
        p.drawText(left, self.MSG_Y + 24,
                   "它没冒出来？直接填 IP 也一样能同步")

        slot = self.MANUAL_SLOT
        paint_inset(p, slot, depth=4, radius=3)

        ab = self.ADD_BTN
        paint_btn(p, ab, "加入", text_color=C_TEXT_DIM, font=font_ui(16, 700),
                  state=self._btn.state("add"))

        sep = self.PANEL.bottom() - FOOTER_PAD - FOOTER_H - 16
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(left, sep, self.PANEL.right() - PAD, sep)

        paint_btn(p, self.CLOSE_BTN, "关闭", text_color=C_TEXT_DIM,
                  font=font_ui(17, 700), state=self._btn.state("close"))
        p.end()

    def _paint_row(self, p: QPainter, i: int, dev: dict) -> None:
        r = self._row_rect(i)
        paint_inset(p, r, depth=2, radius=3)

        p.setFont(font_ui(17, 700))
        p.setPen(C_TEXT)
        p.drawText(QRect(r.left() + 16, r.top() + 12, r.width() - 140, 24),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   str(dev.get("name") or dev["ip"]))

        p.setFont(font_ui(12))
        p.setPen(C_TEXT_OFF)
        p.drawText(QRect(r.left() + 16, r.top() + 40, r.width() - 140, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{dev['ip']}:{dev['port']} · {_ago(self._seen.get(dev['ip'], 0))}")

        b = self._sync_rect(i)
        busy = self._busy == "sync"
        paint_btn(p, b, "同步中" if busy else "同步",
                  text_color=C_TEXT_OFF if busy else C_TEXT_DIM,
                  font=font_ui(14, 700), state=self._btn.state(f"sync:{i}"))
