"""库身份：给当前这个保险柜起个名字、挑个颜色。

一台机器上可以有多个库（给家里另一个人用），锁屏上靠主密码决定进哪个库，
进了库才看得到「某某的保险柜」这个标识——解锁前一个字都不泄露。

对外：
    panel = ProfilePanel(parent)
    panel.set_profile(name, color)     # 打开前把现值塞进去
    panel.saved.connect(fn)            # (name, color)
    panel.cancelled.connect(fn)
"""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

from ui_theme import (
    C_DANGER,
    C_EDGE_LO,
    C_GLOW,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    C_WARN,
    font_ui,
    paint_btn,
    paint_inset,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

W, H = 760, 1340
PANEL = QRect(88, 450, 584, 440)
PAD = 28
NAME_SLOT = QRect(116, 596, 528, 52)
SWATCH_Y = 722
SWATCH_W = 84
SWATCH_GAP = 14

COLORS = (("green", "#4DFFA6", "绿"),
          ("blue", "#5AC8FF", "蓝"),
          ("yellow", "#FFC94D", "黄"))

MAX_LEN = 16


class ProfilePanel(QWidget):
    saved = Signal(str, str)
    cancelled = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._hover = None
        self._msg = ""
        self._msg_bad = False
        self._color = "green"

        self._name = QLineEdit(self)
        self._name.setPlaceholderText("例：雷旭 · 留空就是「我的保险柜」")
        self._name.setMaxLength(MAX_LEN)
        self._name.setStyleSheet(
            "QLineEdit{background:transparent;border:none;color:#E6E8EB;"
            "selection-background-color:#2E7D5B;selection-color:#F2FFF8;"
            "padding:0 12px;}"
        )
        self._name.setFont(font_ui(18, 600))
        self._name.setGeometry(NAME_SLOT.adjusted(12, 6, -12, -6))

        self.CLOSE_BTN = QRect(PANEL.right() - PAD - 96, PANEL.top() + 22, 96, 44)
        self.SWATCHES = {
            key: QRect(NAME_SLOT.left() + i * (SWATCH_W + SWATCH_GAP), SWATCH_Y,
                       SWATCH_W, 46)
            for i, (key, _hex, _n) in enumerate(COLORS)
        }
        # 页脚：两键等宽 256、间距 16、右对齐，距面板底 16，键高 46
        _foot_w = (PANEL.width() - PAD * 2 - 16) // 2
        self.CANCEL_BTN = QRect(PANEL.left() + PAD,
                                PANEL.bottom() - 16 - 46, _foot_w, 46)
        self.SAVE_BTN = QRect(PANEL.right() - PAD - _foot_w,
                              PANEL.bottom() - 16 - 46, _foot_w, 46)
        self._btn = BtnLayer()

    def _register(self) -> None:
        self._btn.clear()
        self._btn.add("close", self.CLOSE_BTN)
        self._btn.add("save", self.SAVE_BTN)
        self._btn.add("cancel", self.CANCEL_BTN)

    # ------------------------------------------------------------ 数据
    def set_profile(self, name: str, color: str = "green") -> None:
        self._name.setText(str(name or ""))
        self._color = color if color in {c[0] for c in COLORS} else "green"
        self._msg = ""
        self._msg_bad = False
        self.update()

    def _save(self) -> None:
        name = self._name.text().strip()[:MAX_LEN]
        self.saved.emit(name, self._color)

    # ------------------------------------------------------------ 交互
    def _hits(self, p):
        if self.CLOSE_BTN.contains(p):
            return "close"
        if self.SAVE_BTN.contains(p):
            return "save"
        if self.CANCEL_BTN.contains(p):
            return "cancel"
        for key, rect in self.SWATCHES.items():
            if rect.contains(p):
                return f"color:{key}"
        return None

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        p = e.position().toPoint()
        self._register()
        key = self._btn.press(p)
        if key in ("close", "cancel"):
            self.cancelled.emit()
            return
        if key == "save":
            self._save()
            return
        hit = self._hits(p)
        if hit and hit.startswith("color:"):
            self._color = hit.split(":", 1)[1]
            self._msg = ""
            self.update()
            return
        if not PANEL.contains(p):
            self.cancelled.emit()

    def mouseMoveEvent(self, e) -> None:
        p = e.position().toPoint()
        self._register()
        self._btn.hot(p)
        hit = self._hits(p)
        if hit != self._hover:
            self._hover = hit
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._save()

    # ------------------------------------------------------------ 绘制
    def paintEvent(self, e) -> None:
        self._register()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)
        paint_panel(p, PANEL, radius=3, base_hex="#1A1D22")

        p.setFont(font_ui(23, 700))
        p.setPen(C_TEXT)
        p.drawText(QRect(PANEL.left() + PAD, PANEL.top() + 34,
                         PANEL.width() - PAD * 2 - 112, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "库名字与颜色")
        p.setFont(font_ui(15, 400))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(PANEL.left() + PAD, PANEL.top() + 66,
                         PANEL.width() - PAD * 2, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "只显示在解锁后的列表屏 · 库文件名和锁屏上不出现")
        # 页头下双线：上 #33383F 1px，下 #070909 1px
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(PANEL.left() + PAD, PANEL.top() + 96,
                   PANEL.right() - PAD, PANEL.top() + 96)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawLine(PANEL.left() + PAD, PANEL.top() + 97,
                   PANEL.right() - PAD, PANEL.top() + 97)
        paint_btn(p, self.CLOSE_BTN, "关闭", state=self._btn.state("close"),
                  font=font_ui(15, 700), radius=2)

        # ---- 名字 ----
        p.setFont(font_ui(17, 700))
        p.setPen(C_TEXT)
        p.drawText(PANEL.left() + PAD, NAME_SLOT.top() - 16, "谁在用这个保险柜")
        paint_inset(p, NAME_SLOT, depth=3, radius=2)
        p.setFont(font_ui(12))
        p.setPen(C_WARN)
        p.drawText(PANEL.left() + PAD, NAME_SLOT.bottom() + 20,
                   f"最多 {MAX_LEN} 个字 · 名字随库加密，换台机器跟着走")

        # ---- 颜色 ----
        p.setFont(font_ui(17, 700))
        p.setPen(C_TEXT)
        p.drawText(PANEL.left() + PAD, SWATCH_Y - 16, "标识颜色")
        for key, hexv, label in COLORS:
            rect = self.SWATCHES[key]
            on = key == self._color
            hot = self._hover == f"color:{key}"
            base = QColor(hexv)
            fill = QColor(base)
            fill.setAlpha(52 if not on else 96)
            p.setPen(QPen(base if (on or hot) else C_EDGE_LO, 2 if on else 1))
            p.setBrush(fill)
            p.drawRoundedRect(rect, 3, 3)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setFont(font_ui(15, 800 if on else 600))
            p.setPen(base if on else C_TEXT_DIM)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"{label}光")

        paint_btn(p, self.SAVE_BTN, "保存", state=self._btn.state("save"),
                  font=font_ui(15, 700), radius=2)
        paint_btn(p, self.CANCEL_BTN, "取消", state=self._btn.state("cancel"),
                  font=font_ui(15, 700), radius=2)

        if self._msg:
            p.setFont(font_ui(14, 700))
            p.setPen(C_DANGER if self._msg_bad else C_GLOW)
            p.drawText(QRect(PANEL.left() + PAD, self.SAVE_BTN.top() - 32,
                             PANEL.width() - PAD * 2, 26),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       self._msg)

