"""备份与恢复面板：把备份真实列出来，能挑一份恢复回去。

三层备份（后端 `Vault` 负责落盘）：
- 滚动：每次保存前留一份，留最近 10 份 —— 挡"刚删错"
- 每天：当天第一次保存前留一份，留 30 天 —— 挡"昨天还好好的"
- 每周：当周第一次保存前留一份，留 8 周 —— 挡"上个月那个密码"

恢复：先拿内存里的钥匙试解，解不开（改主密码之前的备份）才要当时的主密码。
恢复前后端一定先把当前库另存一份，恢复错了还能回来。
"""

from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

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

PANEL = QRect(48, 190, 664, 960)
PANEL_ASK = QRect(48, 420, 664, 470)     # 要密码时收成一个小框，别摊一屏空
PAD = 28
LIST_TOP = 168          # 相对面板顶部
ROW_H = 74
ROW_GAP = 8
VISIBLE = 7

TIER_NAME = {"rolling": "滚动", "daily": "每天", "weekly": "每周"}
TIER_HINT = {"rolling": "最近 10 次保存", "daily": "留 30 天", "weekly": "留 8 周"}
TIER_COLOR = {"rolling": None, "daily": C_GLOW, "weekly": C_WARN}


def _when(mtime: float) -> str:
    lt = time.localtime(mtime)
    if lt.tm_year == time.localtime().tm_year:
        return time.strftime("%m-%d %H:%M", lt)
    return time.strftime("%Y-%m-%d %H:%M", lt)


def _ago(mtime: float) -> str:
    delta = time.time() - mtime
    if delta < 90:
        return "刚刚"
    if delta < 3600:
        return f"{int(delta // 60)} 分钟前"
    if delta < 86400:
        return f"{int(delta // 3600)} 小时前"
    return f"{int(delta // 86400)} 天前"


def _size(n: int) -> str:
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f} MB"
    return f"{max(1, round(n / 1024))} KB"


class _Edit(QLineEdit):
    """透明密码框：底色边框交给自绘槽。"""

    def __init__(self, parent: QWidget, placeholder: str):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setEchoMode(QLineEdit.EchoMode.Password)
        self.setStyleSheet(
            "QLineEdit{background:transparent;border:none;color:#E6E8EB;"
            "selection-background-color:#2E7D5B;selection-color:#F2FFF8;"
            "padding:0 12px;}"
        )
        self.setFont(font_ui(18, 600))


class BackupPanel(QWidget):
    restored = Signal(dict)      # 恢复后的统计：{"rows": n, "msg": str}
    closed = Signal()

    def __init__(self, vault=None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._vault = vault
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._scroll = 0
        self._armed = None            # 等二次确认的那份 path
        self._armed_at = 0.0
        self._pending = None          # 等主密码的那份 snapshot
        self._asking = False
        self._msg = ""
        self._msg_kind = "ok"
        self._btn = BtnLayer()

        self._pw = _Edit(self, "那份备份当时的主密码")
        self._pw.hide()
        self._pw.returnPressed.connect(self.confirm_password)

        self._build_geometry()

    # ---------------------------------------------------------------- 几何
    def _build_geometry(self) -> None:
        pan = PANEL_ASK if self._asking else PANEL
        # 页脚：两键等宽 220、间距 16、右对齐，距面板底 16，键高 46
        close_btn = QRect(pan.right() - PAD - 220, pan.bottom() - 16 - 46, 220, 46)
        backup_btn = QRect(close_btn.left() - 16 - 220, close_btn.top(), 220, 46)
        self._geo = {
            "panel": pan,
            "row_x": pan.left() + PAD,
            "row_w": pan.width() - PAD * 2,
            "list_y": pan.top() + LIST_TOP,
            "backup": backup_btn,
            "close": close_btn,
            "slot": QRect(pan.left() + PAD, pan.top() + LIST_TOP + 8,
                          pan.width() - PAD * 2, 60),
        }
        self._pw.setGeometry(self._geo["slot"].adjusted(1, 1, -1, -1))
        # 登记按钮：能不能点在这里定死，绘制与点击读同一份
        self._btn.clear()
        self._btn.add("backup", self._geo["backup"])
        self._btn.add("close", self._geo["close"])
        rows = self.rows()
        for i in range(min(VISIBLE, max(0, len(rows) - self._scroll))):
            self._btn.add(f"restore:{i}", self._restore_rect(i))

    @property
    def PANEL(self) -> QRect:
        return self._geo["panel"]

    @property
    def ROW_X(self) -> int:
        return self._geo["row_x"]

    @property
    def ROW_W(self) -> int:
        return self._geo["row_w"]

    @property
    def LIST_Y(self) -> int:
        return self._geo["list_y"]

    @property
    def BACKUP_BTN(self) -> QRect:
        return self._geo["backup"]

    @property
    def CLOSE_BTN(self) -> QRect:
        return self._geo["close"]

    @property
    def PW_SLOT(self) -> QRect:
        return self._geo["slot"]

    # ---------------------------------------------------------------- 数据
    def set_vault(self, vault) -> None:
        self._vault = vault
        self._scroll = 0
        self._armed = None
        self._pending = None
        self._asking = False
        self._pw.clear()
        self._pw.hide()
        self.update()

    def rows(self) -> list[dict]:
        if self._vault is None:
            return []
        try:
            return self._vault.snapshots()
        except Exception:
            return []

    def counts(self) -> dict:
        out = {"rolling": 0, "daily": 0, "weekly": 0}
        for r in self.rows():
            out[r["tier"]] = out.get(r["tier"], 0) + 1
        return out

    def _max_scroll(self) -> int:
        return max(0, len(self.rows()) - VISIBLE)

    def _row_rect(self, i: int) -> QRect:
        return QRect(self.ROW_X, self.LIST_Y + i * (ROW_H + ROW_GAP), self.ROW_W, ROW_H)

    def _restore_rect(self, i: int) -> QRect:
        r = self._row_rect(i)
        return QRect(r.right() - 12 - 104, r.top() + 17, 104, 40)

    def _hit_row(self, pos) -> int:
        for i in range(min(VISIBLE, len(self.rows()) - self._scroll)):
            if self._row_rect(i).contains(pos):
                return i
        return -1

    def _say(self, msg: str, kind: str = "ok") -> None:
        self._msg = msg
        self._msg_kind = kind
        self.update()

    # ---------------------------------------------------------------- 动作
    def backup_now(self) -> tuple[bool, str]:
        """手动立刻备份一份（放滚动目录，等于多一个还原点）。"""
        if self._vault is None or not getattr(self._vault, "unlocked", False):
            return False, "库还没解锁"
        try:
            self._vault._rolling_backup()
        except Exception as exc:                  # noqa: BLE001
            return False, f"备份没成功：{exc}"
        return True, "已备份一份"

    def start_restore(self, index: int) -> tuple[bool, str]:
        """点「恢复」：第一次只上膛，第二次真恢复。返回 (成功, 人话)。"""
        rows = self.rows()
        if not (0 <= index < len(rows)):
            return False, "这一行已经不在了"
        snap = rows[index]
        now = time.time()
        if self._armed != snap["path"] or self._armed_at < now:
            self._armed = snap["path"]
            self._armed_at = now + 3
            tip = f"再点一次就用 {_when(snap['mtime'])} 那份覆盖现在这条库"
            self._say(tip, "warn")
            return False, tip

        self._armed = None
        ok, msg = self._vault.restore_from(snap["path"])
        if ok:
            self._finish(msg)
            return True, msg
        if "主密码" in msg and "别的主密码" in msg:
            self._pending = snap
            self._asking = True
            self._pw.clear()
            self._pw.show()
            self._pw.setFocus()
            self._msg = ""            # 副标题已经说清楚了，别再压一行重复的
            self._build_geometry()
            self.update()
            return False, "要主密码"
        self._say(msg, "err")
        return False, msg

    def confirm_password(self) -> tuple[bool, str]:
        if not self._asking or self._pending is None:
            return False, "没有等待中的恢复"
        pwd = self._pw.text()
        if not pwd:
            self._say("先输入那份备份当时的主密码", "err")
            return False, "空密码"
        ok, msg = self._vault.restore_from(self._pending["path"], pwd)
        if ok:
            self._asking = False
            self._pending = None
            self._pw.clear()
            self._pw.hide()
            self._finish(msg)
            return True, msg
        self._say(msg, "err")
        return False, msg

    def cancel_password(self) -> None:
        self._asking = False
        self._pending = None
        self._pw.clear()
        self._pw.hide()
        self._say("恢复取消了")
        self.update()

    def _finish(self, msg: str) -> None:
        self._say(msg)
        self._scroll = min(self._scroll, self._max_scroll())
        self.update()
        rows = 0
        if self._vault is not None and getattr(self._vault, "data", None):
            rows = len(self._vault.entries())
        self.restored.emit({"rows": rows, "msg": msg})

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
        if self._asking:
            if key == "backup":
                self.cancel_password()
                return
            if key == "close":
                self.confirm_password()
                return
            if not self.PANEL.contains(p):
                self.cancel_password()
            return
        if key == "backup":
            ok, msg = self.backup_now()
            if ok:
                self._scroll = 0
            self._say(msg, "err" if not ok else "ok")
            return
        if key and key.startswith("restore:"):
            i = int(key.split(":", 1)[1])
            self.start_restore(self._scroll + i)
            return
        if not self.PANEL.contains(p):
            self.closed.emit()

    def wheelEvent(self, e) -> None:
        step = -1 if e.angleDelta().y() > 0 else 1
        self._scroll = max(0, min(self._max_scroll(), self._scroll + step))
        self.update()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            if self._asking:
                self.cancel_password()
            else:
                self.closed.emit()
            return
        if self._asking:
            return
        if e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if e.key() == Qt.Key.Key_Down else -1
            self._scroll = max(0, min(self._max_scroll(), self._scroll + step))
            self.update()

    # ---------------------------------------------------------------- 绘制
    def paintEvent(self, e) -> None:
        self._build_geometry()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 240))
        paint_vignette(p, self.rect(), strength=120)
        paint_panel(p, self.PANEL, radius=3, base_hex="#1A1D22")

        rows = self.rows()
        cnt = self.counts()
        pan = self.PANEL

        p.setFont(font_ui(23, 700))
        p.setPen(C_TEXT)
        p.drawText(QRect(pan.left() + PAD, pan.top() + 34, pan.width() - PAD * 2, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "备份与恢复")

        latest = rows[0]["mtime"] if rows else None
        sub = (f"一共 {len(rows)} 份 · 最近 {_ago(latest)}" if latest
               else "还没有备份")
        p.setFont(font_ui(15, 400))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(pan.left() + PAD, pan.top() + 66, pan.width() - PAD * 2, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, sub)

        # 页头下双线：上 #33383F 1px，下 #070909 1px
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(pan.left() + PAD, pan.top() + 96, pan.right() - PAD, pan.top() + 96)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawLine(pan.left() + PAD, pan.top() + 97, pan.right() - PAD, pan.top() + 97)

        # 三层各自留了几份，一眼看清备份策略在干什么
        x = pan.left() + PAD
        for tier in ("rolling", "daily", "weekly"):
            chip = QRect(x, pan.top() + 92, 196, 46)
            paint_inset(p, chip, depth=2, radius=3)
            p.setFont(font_ui(15, 700))
            p.setPen(TIER_COLOR[tier] or C_TEXT_DIM)
            p.drawText(QRect(chip.left() + 12, chip.top() + 6, chip.width() - 24, 20),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"{TIER_NAME[tier]} {cnt.get(tier, 0)} 份")
            p.setFont(font_ui(11))
            p.setPen(C_TEXT_OFF)
            p.drawText(QRect(chip.left() + 12, chip.top() + 24, chip.width() - 24, 18),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       TIER_HINT[tier])
            x += 204

        if self._asking:
            paint_inset(p, self.PW_SLOT, depth=3, radius=3)
            p.setFont(font_ui(14, 700))
            p.setPen(C_WARN)
            p.drawText(QRect(pan.left() + PAD, pan.top() + LIST_TOP + 76,
                             pan.width() - PAD * 2, 22),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       "输完按回车确认；Esc 取消")
            p.setFont(font_ui(13))
            p.setPen(C_TEXT_OFF)
            snap = self._pending or {}
            when = _when(snap["mtime"]) if snap.get("mtime") else "—"
            tier = TIER_NAME.get(snap.get("tier", ""), "")
            p.drawText(QRect(pan.left() + PAD, pan.top() + LIST_TOP + 104,
                             pan.width() - PAD * 2, 22),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"要恢复的是 {when} 那份（{tier}），会覆盖现在的库")
        elif not rows:
            p.setFont(font_ui(16, 600))
            p.setPen(C_TEXT_DIM)
            p.drawText(QRect(pan.left(), self.LIST_Y + 40, pan.width(), 40),
                       Qt.AlignmentFlag.AlignCenter, "还没有备份，点左下角先备一份")
        else:
            for i in range(min(VISIBLE, len(rows) - self._scroll)):
                self._paint_row(p, i, rows[self._scroll + i])

            rest = len(rows) - self._scroll - min(VISIBLE, len(rows) - self._scroll)
            if rest > 0:
                p.setFont(font_ui(12))
                p.setPen(C_TEXT_OFF)
                p.drawText(QRect(pan.left(),
                                 self.LIST_Y + VISIBLE * (ROW_H + ROW_GAP), pan.width(), 22),
                           Qt.AlignmentFlag.AlignHCenter,
                           f"↓ 还有 {rest} 份，滚轮往下翻")

        # 提示行：贴在页脚分隔线上方
        sep = pan.bottom() - 16 - 46 - 16
        box = QRect(pan.left() + PAD, sep - 32, pan.width() - PAD * 2, 24)
        if self._msg:
            p.setFont(font_ui(13, 700))
            p.setPen({"err": C_GLOW_RED, "warn": C_WARN}.get(self._msg_kind, C_GLOW))
            p.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       self._msg)

        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(pan.left() + PAD, sep, pan.right() - PAD, sep)

        paint_btn(p, self.BACKUP_BTN,
                  "取消" if self._asking else "立刻备份",
                  accent=not self._asking,
                  text_color=C_TEXT_DIM if self._asking else C_GLOW,
                  font=font_ui(16, 700),
                  state=self._btn.state("backup"))

        paint_btn(p, self.CLOSE_BTN,
                  "确认恢复" if self._asking else "关闭",
                  accent=self._asking,
                  text_color=C_GLOW if self._asking else C_TEXT_DIM,
                  font=font_ui(17, 800 if self._asking else 700),
                  state=self._btn.state("close"))

        p.end()

    def _paint_row(self, p: QPainter, i: int, snap: dict) -> None:
        r = self._row_rect(i)
        paint_inset(p, r, depth=2, radius=3)

        # 类型牌：日/周用荧光色，滚动是常规灰
        tag = QRect(r.left() + 14, r.top() + 17, 68, 40)
        paint_panel(p, tag, radius=3, base_hex="#20252A")
        p.setFont(font_ui(14, 700))
        p.setPen(TIER_COLOR.get(snap["tier"]) or C_TEXT_OFF)
        p.drawText(tag, Qt.AlignmentFlag.AlignCenter, TIER_NAME.get(snap["tier"], "?"))

        p.setFont(font_ui(17, 700))
        p.setPen(C_TEXT)
        p.drawText(QRect(r.left() + 96, r.top() + 12, r.width() - 96 - 130, 24),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   _when(snap["mtime"]))

        p.setFont(font_ui(12))
        p.setPen(C_TEXT_OFF)
        p.drawText(QRect(r.left() + 96, r.top() + 38, r.width() - 96 - 130, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{_ago(snap['mtime'])} · {_size(snap['size'])} · {snap['name']}")

        armed = self._armed == snap["path"] and self._armed_at > time.time()
        b = self._restore_rect(i)
        paint_btn(p, b, "确认恢复？" if armed else "恢复",
                  danger=armed,
                  text_color=C_GLOW_RED if armed else C_TEXT_DIM,
                  font=font_ui(14, 700 if armed else 600),
                  state=self._btn.state(f"restore:{i}"))
