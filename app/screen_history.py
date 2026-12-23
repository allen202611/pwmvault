"""密码历史面板：一条条目改过的旧密码都在这儿，能看、能复制。

为什么要有：改密码改错了、网站回滚到旧密码、客服要你提供上一次用的密码 ——
这些都发生过。旧密码不留在库里，就永远找不回来了。

观感与回收站/设置同一套：遮罩 + 面板 + 凹槽行 + 荧光绿主键。
数据读 vault.data 里 entry["history"]（后端 upsert 时自动写，最多 5 条）。
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui_theme import (
    C_EDGE_LO,
    C_GLOW,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    font_num,
    font_ui,
    paint_btn,
    paint_inset,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

W, H = 760, 1340

PANEL = QRect(48, 190, 664, 980)
PAD = 28
LIST_TOP = 132
ROW_H = 68
ROW_GAP = 8
VISIBLE = 8

BTN_W, BTN_H = 76, 40


def _when(raw: str) -> str:
    raw = str(raw or "")
    if len(raw) >= 16 and raw[10] in "T ":
        return f"{raw[0:10]}  {raw[11:16]}"
    return raw[:16] or "—"


def _mask(pwd: str) -> str:
    n = len(pwd or "")
    if n <= 4:
        return "•" * max(2, n)
    return "•" * min(n, 18)


class HistoryPanel(QWidget):
    copy_password = Signal(str, str)   # (密码, 条目标题)
    closed = Signal()

    def __init__(self, vault=None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._vault = vault
        self._title = ""
        self._entry_id = ""
        self._scroll = 0
        self._shown = -1          # 正在显示明文的那一行
        self._shown_until = 0.0
        self._msg = ""
        self._msg_red = False
        self._btn = BtnLayer()
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

        self._hide_timer = QTimer(self)
        self._hide_timer.setInterval(200)
        self._hide_timer.timeout.connect(self._tick_hide)

        self._build_geometry()

    # ---------------------------------------------------------------- 几何
    def _panel(self) -> QRect:
        n = len(self.rows())
        if n == 0:
            h = 440
        else:
            h = LIST_TOP + min(n, VISIBLE) * (ROW_H + ROW_GAP) + 150
            h = max(400, min(980, h))
        return QRect(48, (H - h) // 2, 664, h)

    def _build_geometry(self) -> None:
        pan = self._panel()
        self._geo = {
            "panel": pan,
            "row_x": pan.left() + PAD,
            "row_w": pan.width() - PAD * 2,
            "list_y": pan.top() + LIST_TOP,
            "close": QRect(pan.right() - PAD - 220, pan.bottom() - 92, 220, 56),
        }
        self._btn.clear()
        self._btn.add("close", self._geo["close"])
        for i in range(min(VISIBLE, max(0, len(self.rows()) - self._scroll))):
            self._btn.add(f"show:{i}", self._show_rect(i))
            self._btn.add(f"copy:{i}", self._copy_rect(i))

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

    def _row_rect(self, i: int) -> QRect:
        return QRect(self.ROW_X, self.LIST_Y + i * (ROW_H + ROW_GAP), self.ROW_W, ROW_H)

    def _show_rect(self, i: int) -> QRect:
        r = self._row_rect(i)
        return QRect(r.right() - 12 - BTN_W, r.top() + 14, BTN_W, BTN_H)

    def _copy_rect(self, i: int) -> QRect:
        r = self._row_rect(i)
        return QRect(r.right() - 12 - BTN_W * 2 - 8, r.top() + 14, BTN_W, BTN_H)

    def _hit_row(self, pos) -> int:
        for i in range(min(VISIBLE, len(self.rows()) - self._scroll)):
            if self._row_rect(i).contains(pos):
                return i
        return -1

    # ---------------------------------------------------------------- 数据
    def set_vault(self, vault) -> None:
        self._vault = vault
        self._scroll = 0
        self._build_geometry()
        self.update()

    def open_for(self, entry_id: str) -> None:
        """换一条条目：重置滚动、收起明文。"""
        self._entry_id = str(entry_id or "")
        self._scroll = 0
        self._shown = -1
        self._msg = ""
        self._msg_red = False
        ent = self.entry() or {}
        self._title = str(ent.get("title") or "未命名")
        self._build_geometry()
        self.update()

    def entry(self) -> dict | None:
        if self._vault is None or not self._entry_id:
            return None
        try:
            return self._vault.get(self._entry_id)
        except Exception:
            return None

    def rows(self) -> list[dict]:
        """最近的改动排最上面。"""
        ent = self.entry() or {}
        hist = list(ent.get("history") or [])
        hist = [h for h in hist if isinstance(h, dict) and h.get("password")]
        hist.reverse()
        return hist

    def _max_scroll(self) -> int:
        return max(0, len(self.rows()) - VISIBLE)

    # ---------------------------------------------------------------- 动作
    def _say(self, msg: str, red: bool = False) -> None:
        self._msg = msg
        self._msg_red = red
        self.update()

    def _tick_hide(self) -> None:
        import time

        if self._shown >= 0 and time.time() >= self._shown_until:
            self._shown = -1
            self._hide_timer.stop()
            self.update()

    def reveal(self, i: int) -> None:
        import time

        self._shown = i
        self._shown_until = time.time() + 10
        self._hide_timer.start()
        self._say("明文 10 秒后自动收回")

    def _copy(self, i: int) -> None:
        rows = self.rows()
        if i < 0 or i >= len(rows):
            return
        pwd = str(rows[i].get("password") or "")
        if not pwd:
            return
        self.copy_password.emit(pwd, self._title)
        self._say("已复制这条旧密码，按设置里的秒数清剪贴板")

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
        if key.startswith("show:"):
            i = int(key.split(":", 1)[1])
            row = self.rows()[self._scroll + i]
            if self._shown == self._scroll + i:
                self._shown = -1
                self._hide_timer.stop()
                self.update()
            else:
                self.reveal(self._scroll + i)
            return
        if key.startswith("copy:"):
            i = int(key.split(":", 1)[1])
            self._copy(self._scroll + i)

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
        top = self.PANEL.top()
        p.setFont(font_ui(22, 800))
        p.setPen(C_TEXT)
        p.drawText(self.PANEL.left() + PAD, top + 50, "密码历史")

        p.setFont(font_ui(13))
        p.setPen(C_TEXT_OFF)
        p.drawText(self.PANEL.left() + PAD, top + 74,
                   f"「{self._title}」改过 {len(rows)} 次密码；旧的留着，改错时能翻回来")

        # 标题下的细分隔线：和设置/回收站同一套"仪表分区"的说法
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(self.PANEL.left() + PAD, top + LIST_TOP - 18,
                   self.PANEL.right() - PAD, top + LIST_TOP - 18)

        if not rows:
            p.setFont(font_ui(16, 600))
            p.setPen(C_TEXT_DIM)
            p.drawText(QRect(self.PANEL.left(), top + 190, self.PANEL.width(), 40),
                       Qt.AlignmentFlag.AlignCenter, "这条还没改过密码")
            p.setFont(font_ui(12))
            p.setPen(C_TEXT_OFF)
            p.drawText(QRect(self.PANEL.left(), top + 228, self.PANEL.width(), 24),
                       Qt.AlignmentFlag.AlignCenter, "在编辑面板换一次密码，旧的就会记到这里")
        else:
            for i in range(min(VISIBLE, len(rows) - self._scroll)):
                idx = self._scroll + i
                row = rows[idx]
                r = self._row_rect(i)
                paint_inset(p, r, depth=2, radius=3)

                p.setFont(font_num(12))
                p.setPen(C_TEXT_OFF)
                p.drawText(QRect(r.left() + 16, r.top() + 10, r.width() - 200, 20),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           _when(row.get("changedAt"))
                           + ("   ·   最近一次" if idx == 0 else ""))

                shown = self._shown == idx
                p.setFont(font_num(15, 700 if shown else 400))
                p.setPen(C_GLOW if shown else C_TEXT_DIM)
                pwd = str(row.get("password") or "")
                p.drawText(QRect(r.left() + 16, r.top() + 34, r.width() - 200, 24),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           pwd if shown else _mask(pwd))

                b = self._show_rect(i)
                paint_btn(p, b, "收起" if shown else "显示",
                          accent=shown, text_color=C_GLOW if shown else C_TEXT_DIM,
                          font=font_ui(14, 700),
                          state=self._btn.state(f"show:{i}"))

                cb = self._copy_rect(i)
                paint_btn(p, cb, "复制", text_color=C_TEXT_DIM,
                          font=font_ui(14, 700),
                          state=self._btn.state(f"copy:{i}"))

        # 提示行
        p.setFont(font_ui(13, 700 if self._msg_red else 400))
        p.setPen(QColor("#FF5C5C") if self._msg_red else C_TEXT_OFF)
        p.drawText(QRect(self.PANEL.left() + PAD, self.PANEL.bottom() - 140,
                         self.PANEL.width() - PAD * 2 - 240, 24),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self._msg or "旧密码也在这本库里，跟着库一起加密")

        c = self.CLOSE_BTN
        paint_btn(p, c, "关闭", text_color=C_TEXT_DIM, font=font_ui(17, 700),
                  state=self._btn.state("close"))
        p.end()
