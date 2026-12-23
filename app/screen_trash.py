"""回收站面板：删掉的条目先放这儿，可以恢复，也可以彻底清掉。

观感与其它面板同一套：遮罩 + 面板 + 凹槽行 + 荧光绿主键。
数据直接读写 vault.data["trash"]（后端只负责存，不负责取）。
"""

from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from pwm import vault as vault_mod
from ui_theme import (
    C_DANGER,
    C_EDGE_LO,
    C_GLOW,
    C_GLOW_RED,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    font_ui,
    paint_btn,
    paint_glow_line,
    paint_inset,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

W, H = 760, 1340

PANEL = QRect(48, 190, 664, 980)
PAD = 28
LIST_TOP = 132          # 相对面板顶部
ROW_H = 64
ROW_GAP = 8
VISIBLE = 9             # 一屏最多 9 行，多的靠滚轮

RESTORE_W, RESTORE_H = 96, 40
DEL_W = 84               # 单条「彻底删」，放在「恢复」左边


def _when(ent: dict) -> str:
    raw = str(ent.get("deletedAt") or "")
    if len(raw) >= 16 and raw[10] in "T ":
        return f"{raw[0:10]} {raw[11:16]}"
    return raw[:16] or "—"


class TrashPanel(QWidget):
    restored = Signal(str)      # entry id
    purged = Signal()
    closed = Signal()

    def __init__(self, vault=None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._vault = vault
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._scroll = 0
        self._armed = 0.0
        self._armed_one = None   # 等二次确认的那条 entry id
        self._armed_one_at = 0.0
        self._msg = ""
        self._msg_red = False
        self._btn = BtnLayer()          # 按钮四态与点击闸门（0.7.20）

        self._build_geometry()

    # ---------------------------------------------------------------- 几何
    def _panel(self) -> QRect:
        """面板高度跟着条目数走：2 条就不要撑满一屏。"""
        n = len(self.rows())
        if n == 0:
            h = 440
        else:
            h = LIST_TOP + min(n, VISIBLE) * (ROW_H + ROW_GAP) + 190
            h = max(440, min(980, h))
        return QRect(48, (H - h) // 2, 664, h)

    def _build_geometry(self) -> None:
        pan = self._panel()
        # 页脚：两键等宽 220、间距 16、右对齐组，距面板底 16，键高 46
        close_btn = QRect(pan.right() - PAD - 220, pan.bottom() - 16 - 46, 220, 46)
        purge_btn = QRect(close_btn.left() - 16 - 220, close_btn.top(), 220, 46)
        self._geo = {
            "panel": pan,
            "row_x": pan.left() + PAD,
            "row_w": pan.width() - PAD * 2,
            "list_y": pan.top() + LIST_TOP,
            "close": close_btn,
            "purge": purge_btn,
        }
        # 登记按钮：能不能点在这里定死，绘制与点击读同一份
        rows = self.rows()
        self._btn.clear()
        self._btn.add("close", self._geo["close"])
        self._btn.add("purge", self._geo["purge"], enabled=bool(rows))
        for i in range(min(VISIBLE, max(0, len(rows) - self._scroll))):
            self._btn.add(f"restore:{i}", self._btn_rect(i))
            self._btn.add(f"del:{i}", self._del_rect(i))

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
    def CLOSE_BTN(self) -> QRect:
        return self._geo["close"]

    @property
    def PURGE_BTN(self) -> QRect:
        return self._geo["purge"]

    # ---------------------------------------------------------------- 数据
    def set_vault(self, vault) -> None:
        self._vault = vault
        self._scroll = 0
        self._build_geometry()
        self.update()

    def rows(self) -> list[dict]:
        if self._vault is None or self._vault.data is None:
            return []
        # 焚毁后的墓碑只是同步用的删除记录，界面上算"已经彻底删掉"
        items = list(self._vault.trash_items())
        items.reverse()                      # 最近删的在最上面
        return items

    def _max_scroll(self) -> int:
        return max(0, len(self.rows()) - VISIBLE)

    def _row_rect(self, i: int) -> QRect:
        return QRect(self.ROW_X, self.LIST_Y + i * (ROW_H + ROW_GAP), self.ROW_W, ROW_H)

    def _btn_rect(self, i: int) -> QRect:
        r = self._row_rect(i)
        return QRect(r.right() - 12 - RESTORE_W, r.top() + 12, RESTORE_W, RESTORE_H)

    def _del_rect(self, i: int) -> QRect:
        r = self._row_rect(i)
        return QRect(r.right() - 12 - RESTORE_W - 10 - DEL_W, r.top() + 12, DEL_W, RESTORE_H)

    def _hit_row(self, pos) -> int:
        for i in range(min(VISIBLE, len(self.rows()) - self._scroll)):
            if self._row_rect(i).contains(pos):
                return i
        return -1

    def _paint_empty(self, p: QPainter) -> None:
        """空态：图标 + 主文案 20 + 副文案 15，整组在内容区垂直居中，主副间距 8。"""
        pan = self.PANEL
        region_top = pan.top() + 96 + 20
        region_bottom = pan.bottom() - 16 - 46 - 16
        cx = pan.center().x()

        icon = 40
        gap1, main_h, gap2, sub_h = 12, 26, 8, 20
        gh = icon + gap1 + main_h + gap2 + sub_h
        top = (region_top + region_bottom) // 2 - gh // 2

        # 垃圾桶线性图标：盖 + 提手 + 桶身
        ir = QRect(cx - icon // 2, top, icon, icon)
        p.save()
        p.setPen(QPen(C_TEXT_DIM, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(ir.left() + 8, ir.top() + 10, ir.right() - 8, ir.top() + 10)
        p.drawLine(cx - 6, ir.top() + 6, cx + 6, ir.top() + 6)
        p.drawRect(QRect(ir.left() + 11, ir.top() + 13, 18, 19))
        p.restore()

        p.setFont(font_ui(20, 600))
        p.setPen(C_TEXT)
        p.drawText(QRect(pan.left(), top + icon + gap1, pan.width(), main_h),
                   Qt.AlignmentFlag.AlignCenter, "回收站是空的")
        p.setFont(font_ui(15, 400))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(pan.left(), top + icon + gap1 + main_h + gap2,
                         pan.width(), sub_h),
                   Qt.AlignmentFlag.AlignCenter, "删掉的条目先存到这里，需要时可以恢复")

    # ---------------------------------------------------------------- 动作
    def restore(self, entry_id: str) -> tuple[bool, str]:
        """把一条从 trash 捞回 entries。返回 (成功, 人话)。"""
        if self._vault is None or self._vault.data is None:
            return False, "库还没解锁"
        trash = self._vault.data.get("trash") or []
        target = next((e for e in trash if e.get("id") == entry_id), None)
        if target is None:
            return False, "这条已经不在回收站了"
        if any(e.get("id") == entry_id for e in self._vault.data.get("entries") or []):
            trash[:] = [e for e in trash if e.get("id") != entry_id]
            self._vault.save()
            return True, "这条本来就在列表里，已从回收站移除"

        target["deletedAt"] = None
        target["updatedAt"] = target.get("updatedAt") or target.get("createdAt")
        self._vault.data.setdefault("entries", []).append(target)
        trash[:] = [e for e in trash if e.get("id") != entry_id]
        self._vault.save()
        try:
            self._vault.audit("restore", target.get("title", ""), "ok")
        except Exception:
            pass
        self._scroll = min(self._scroll, self._max_scroll())
        return True, f"已恢复「{target.get('title', '') or '未命名'}」"

    def purge_one(self, entry_id: str) -> tuple[bool, str]:
        """一条彻底删掉，不进回收站了。返回 (成功, 人话)。

        不物理抹掉：换成一块只有 id 和删除时间的墓碑，界面不再显示。
        这样另一台离线过的电脑再推上来也盖不回来（见 vault.tombstone）。
        """
        if self._vault is None or self._vault.data is None:
            return False, "库还没解锁"
        trash = self._vault.data.get("trash") or []
        target = next((e for e in trash if e.get("id") == entry_id), None)
        if target is None:
            return False, "这条已经不在回收站了"
        if target.get("purged"):
            trash[:] = [e for e in trash if e.get("id") != entry_id]
        else:
            for idx, ent in enumerate(trash):
                if ent.get("id") == entry_id:
                    trash[idx] = vault_mod.tombstone(ent)
                    break
        self._vault.save()
        try:
            self._vault.audit("purge", target.get("title", ""), "ok")
        except Exception:
            pass
        self._scroll = min(self._scroll, self._max_scroll())
        return True, f"已彻底删掉「{target.get('title', '') or '未命名'}」"

    def purge_all(self) -> tuple[bool, str]:
        if self._vault is None or self._vault.data is None:
            return False, "库还没解锁"
        trash = self._vault.data.get("trash") or []
        live = [e for e in trash if isinstance(e, dict) and not e.get("purged")]
        n = len(live)
        if n == 0:
            return False, "回收站本来就是空的"
        # 焚毁而不是清空：墓碑留着，另一台离线过的电脑推上来也盖不回来
        self._vault.data["trash"] = [vault_mod.tombstone(e) for e in live] + [
            e for e in trash if isinstance(e, dict) and e.get("purged")]
        self._vault.save()
        try:
            self._vault.audit("purge", f"{n} 条", "ok")
        except Exception:
            pass
        self._scroll = 0
        return True, f"已彻底清掉 {n} 条，找不回来了"

    def _say(self, msg: str, red: bool = False) -> None:
        self._msg = msg
        self._msg_red = red
        self.update()

    # ---------------------------------------------------------------- 事件
    def mouseMoveEvent(self, e) -> None:
        if self._btn.hot(e.position().toPoint()):
            self.update()

    def leaveEvent(self, e) -> None:
        if self._btn.leave():
            self.update()

    def mousePressEvent(self, e) -> None:
        p = e.position().toPoint()
        # 唯一闸门：禁用的键在这里就被吃掉，下面的分支一律只有启用态能走到
        key = self._btn.press(p)
        if key is None:
            if not self.PANEL.contains(p):
                self.closed.emit()
            return
        if key == "close":
            self.closed.emit()
            return
        if key == "purge":
            if self._armed > time.time():
                self._armed = 0.0
                ok, msg = self.purge_all()
                self._say(msg, not ok)
                if ok:
                    self.purged.emit()
            else:
                self._armed = time.time() + 3
                self._say("再点一次就彻底删掉，不能恢复", True)
            return
        if key.startswith("restore:"):
            i = int(key.split(":", 1)[1])
            ent = self.rows()[self._scroll + i]
            ok, msg = self.restore(str(ent.get("id")))
            self._say(msg, not ok)
            if ok:
                self.restored.emit(str(ent.get("id")))
            return
        if key.startswith("del:"):
            i = int(key.split(":", 1)[1])
            ent = self.rows()[self._scroll + i]
            eid = str(ent.get("id"))
            now = time.time()
            if self._armed_one == eid and self._armed_one_at > now:
                self._armed_one = None
                ok, msg = self.purge_one(eid)
                self._say(msg, not ok)
                if ok:
                    self.purged.emit()
            else:
                switching = bool(self._armed_one) and self._armed_one != eid
                self._armed_one = eid
                self._armed_one_at = now + 3
                self._say("已换成这一条，再点一次才删" if switching
                          else "再点一次就彻底删掉，不能恢复", True)
            return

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
        self._build_geometry()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)
        paint_panel(p, self.PANEL, radius=3, base_hex="#1A1D22")

        rows = self.rows()
        p.setFont(font_ui(23, 700))
        p.setPen(C_TEXT)
        p.drawText(QRect(self.PANEL.left() + PAD, self.PANEL.top() + 34,
                         self.PANEL.width() - PAD * 2, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "回收站")
        p.setFont(font_ui(15, 400))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(self.PANEL.left() + PAD, self.PANEL.top() + 66,
                         self.PANEL.width() - PAD * 2, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"删掉的先放这儿，一共 {len(rows)} 条；恢复就回列表")

        # 页头下双线：上 #33383F 1px，下 #070909 1px
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(self.PANEL.left() + PAD, self.PANEL.top() + 96,
                   self.PANEL.right() - PAD, self.PANEL.top() + 96)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawLine(self.PANEL.left() + PAD, self.PANEL.top() + 97,
                   self.PANEL.right() - PAD, self.PANEL.top() + 97)

        if not rows:
            self._paint_empty(p)
        else:
            for i in range(min(VISIBLE, len(rows) - self._scroll)):
                ent = rows[self._scroll + i]
                r = self._row_rect(i)
                paint_inset(p, r, depth=2, radius=3)

                p.setFont(font_ui(16, 700))
                p.setPen(C_TEXT)
                title = ent.get("title") or "未命名"
                p.drawText(QRect(r.left() + 16, r.top() + 10, r.width() - 208, 22),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)

                p.setFont(font_ui(12))
                p.setPen(C_TEXT_OFF)
                sub = ent.get("account") or ent.get("url") or "—"
                p.drawText(QRect(r.left() + 16, r.top() + 34, r.width() - 208, 20),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           f"{sub} · 删于 {_when(ent)}")

                b = self._btn_rect(i)
                paint_btn(p, b, "恢复", accent=True, font=font_ui(15, 700),
                          state=self._btn.state(f"restore:{i}"))

                armed_one = (self._armed_one == str(ent.get("id"))
                             and self._armed_one_at > time.time())
                d = self._del_rect(i)
                paint_btn(p, d, "确认删？" if armed_one else "彻底删",
                          danger=True, accent=armed_one,
                          font=font_ui(14, 700 if armed_one else 600),
                          state=self._btn.state(f"del:{i}"))

        # 提示行：贴在页脚分隔线上方
        sep = self.PANEL.bottom() - 16 - 46 - 16
        box = QRect(self.PANEL.left() + PAD, sep - 32, self.PANEL.width() - PAD * 2, 24)
        if self._msg:
            p.setFont(font_ui(13, 700))
            p.setPen(C_GLOW_RED if self._msg_red else C_GLOW)
            p.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._msg)

        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(self.PANEL.left() + PAD, sep, self.PANEL.right() - PAD, sep)

        armed = bool(self._armed) and self._armed > time.time()
        paint_btn(p, self.PURGE_BTN, "确认清空？" if armed else "清空回收站",
                  danger=True, accent=armed, font=font_ui(16, 700),
                  state=self._btn.state("purge"))

        paint_btn(p, self.CLOSE_BTN, "关闭", font=font_ui(17, 700),
                  state=self._btn.state("close"))

        p.end()
