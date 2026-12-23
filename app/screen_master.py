"""主密码面板：两种形态。

- mode="change"：改主密码（当前 / 新 / 再输一次）→ vault.change_master
- mode="create"：第一次用，设定主密码（新 / 再输一次）→ vault.create

和新建条目同一套观感：遮罩 + 面板 + 凹槽 + 荧光绿主键。
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

from ui_theme import (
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

FIELD_GAP = 84

# 两种形态的版式：(面板, 首字段 y, 错误行 y, 分隔线 y, 按钮 y)
# 页脚按钮高 46、距面板底 16，按钮 y 由面板高反推：h - 16 - 46
LAYOUT = {
    "change": (QRect(48, 372, 664, 600), 120, 404, 448, 538),
    "create": (QRect(48, 424, 664, 492), 120, 300, 344, 430),
}

FIELDS = {
    "change": [
        ("current", "当前主密码", "现在用的那个"),
        ("new", "新主密码", "至少 8 位"),
        ("confirm", "再输一次", "和新密码保持一致"),
    ],
    "create": [
        ("new", "主密码", "至少 8 位，忘了打不开"),
        ("confirm", "再输一次", "和上面保持一致"),
    ],
}


class _Edit(QLineEdit):
    """透明密码框：底色边框由自绘槽负责。"""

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


class ChangeMasterPanel(QWidget):
    submitted = Signal(str, str)     # (当前, 新)；create 时当前恒为 ""
    cancelled = Signal()

    def __init__(self, parent: QWidget | None = None, mode: str = "change"):
        super().__init__(parent)
        self._mode = mode if mode in LAYOUT else "change"
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._error = ""
        self._busy = False
        self._edits: dict[str, _Edit] = {}
        self._slots: dict[str, QRect] = {}
        self._show_pwd = False        # 眼睛：把掩码临时换成明文，核对用
        self._caps = False
        self._btn = BtnLayer()
        self.setMouseTracking(True)

        pan, field_top, _e, _s, btn_y = LAYOUT[self._mode]
        self.PANEL = pan
        self._field_top = field_top
        self._err_y = _e
        self._sep_y = _s
        self._btn_y = btn_y
        self._fields = FIELDS[self._mode]

        for i, (key, _label, ph) in enumerate(self._fields):
            slot = QRect(self.PANEL.left() + 28,
                         self.PANEL.top() + field_top + i * FIELD_GAP + 22,
                         self.PANEL.width() - 56, 52)
            self._slots[key] = slot
            ed = _Edit(self, ph)
            # 右边留 44px 给眼睛键：输入框不能盖住它，否则点不到
            ed.setGeometry(slot.adjusted(1, 1, -44, -1))
            ed.returnPressed.connect(self._submit)
            self._edits[key] = ed

        order = [self._edits[k] for k, *_ in self._fields]
        for a, b in zip(order, order[1:]):
            QWidget.setTabOrder(a, b)

        self._caps_timer = QTimer(self)
        self._caps_timer.setInterval(500)
        self._caps_timer.timeout.connect(self._tick_caps)
        self._caps_timer.start()

        # 页脚：两键等宽、间距 16、右对齐，键高 46，距面板底 16
        _foot_w = (self.PANEL.width() - 56 - 16) // 2
        self.CANCEL_BTN = QRect(self.PANEL.left() + 28,
                                self.PANEL.top() + btn_y, _foot_w, 46)
        self.OK_BTN = QRect(self.PANEL.right() - 28 - _foot_w,
                            self.PANEL.top() + btn_y, _foot_w, 46)

    def _register_buttons(self) -> None:
        self._btn.clear()
        self._btn.add("cancel", self.CANCEL_BTN, enabled=not self._busy)
        self._btn.add("ok", self.OK_BTN, enabled=not self._busy)

    # 兼容旧调用
    @property
    def PANEL_(self) -> QRect:
        return self.PANEL

    # ---------------------------------------------------------------- 数据
    def reset(self) -> None:
        for ed in self._edits.values():
            ed.clear()
        self._error = ""
        self._busy = False
        if self._show_pwd:
            self._toggle_echo()      # 关掉面板再进来，掩码要回来
        self.update()

    def fail(self, msg: str) -> None:
        """主窗口回填错误（比如后端说原密码不对）。"""
        self._busy = False
        self._error = msg
        first = self._edits[self._fields[0][0]]
        first.setFocus()
        first.selectAll()
        self.update()

    def ok(self) -> None:
        self._busy = False

    def focus_first(self) -> None:
        self._edits[self._fields[0][0]].setFocus()

    # 眼睛键：只看这一屏，不改任何数据；关掉面板再进来默认又是掩码
    def _eye_rect(self, key: str) -> QRect:
        slot = self._slots[key]
        return QRect(slot.right() - 42, slot.top() + 8, 34, 36)

    def _toggle_echo(self) -> bool:
        self._show_pwd = not self._show_pwd
        for ed in self._edits.values():
            ed.setEchoMode(QLineEdit.EchoMode.Normal if self._show_pwd
                           else QLineEdit.EchoMode.Password)
        self.update()
        return self._show_pwd

    def _tick_caps(self) -> None:
        try:
            from shell import caps_locked

            on = bool(caps_locked())
        except Exception:
            on = False
        if on != self._caps:
            self._caps = on
            self.update()

    def _submit(self) -> None:
        if self._busy:
            return
        cur = self._edits["current"].text() if "current" in self._edits else ""
        new = self._edits["new"].text()
        again = self._edits["confirm"].text()

        if self._mode == "change":
            if not cur:
                self.fail("先输当前主密码")
                return
            if new == cur:
                self.fail("新密码和原来一样")
                return
        if len(new) < 8:
            self.fail("密码至少 8 位")
            return
        if new != again:
            self.fail("两次输入不一致")
            return
        self._error = ""
        self._busy = True
        self.update()
        self.submitted.emit(cur, new)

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
        if key is not None:
            if key == "cancel":
                self.cancelled.emit()
                return
            if key == "ok":
                self._submit()
                return
        for k in self._slots:
            if self._eye_rect(k).contains(p) and not self._busy:
                self._toggle_echo()
                return
        if not self.PANEL.contains(p) and not self._busy:
            self.cancelled.emit()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape and not self._busy:
            self.cancelled.emit()

    def _paint_eye(self, p: QPainter, key: str) -> None:
        """眼睛：睁着=明文，闭着（带斜杠）=掩码。纯几何，不用 emoji。"""
        er = self._eye_rect(key)
        c = er.center()
        col = C_GLOW if self._show_pwd else C_TEXT_OFF
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(col, 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPoint(c.x(), c.y()), 9, 6)
        if self._show_pwd:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPoint(c.x(), c.y()), 3, 3)
        else:
            p.drawLine(c.x() - 8, c.y() + 5, c.x() + 8, c.y() - 5)
        p.restore()

    # ---------------------------------------------------------------- 绘制
    def paintEvent(self, e) -> None:
        self._register_buttons()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)
        paint_panel(p, self.PANEL, radius=3, base_hex="#1A1D22")

        if self._mode == "create":
            title, sub = "第一次用 · 设定主密码", "只存在这台机器上，不上传、不联网"
            hint = "忘了打不开，也找不回；建议记在只有你知道的地方"
            ok_text = "建库并使用"
        else:
            title, sub = "改主密码", "整库重新加密，改完旧密码立刻失效"
            hint = "新密码不写进任何日志，忘了没法找回"
            ok_text = "确认修改"

        p.setFont(font_ui(23, 700))
        p.setPen(C_TEXT)
        p.drawText(QRect(self.PANEL.left() + 28, self.PANEL.top() + 34,
                         self.PANEL.width() - 56, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)
        p.setFont(font_ui(15, 400))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(self.PANEL.left() + 28, self.PANEL.top() + 66,
                         self.PANEL.width() - 56, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, sub)
        # 页头下双线：上 #33383F 1px，下 #070909 1px
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(self.PANEL.left() + 28, self.PANEL.top() + 96,
                   self.PANEL.right() - 28, self.PANEL.top() + 96)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawLine(self.PANEL.left() + 28, self.PANEL.top() + 97,
                   self.PANEL.right() - 28, self.PANEL.top() + 97)

        for i, (key, label, _ph) in enumerate(self._fields):
            y = self.PANEL.top() + self._field_top + i * FIELD_GAP
            p.setFont(font_ui(12, 600))
            p.setPen(C_TEXT if i == 0 or self._mode == "create" else C_TEXT_DIM)
            p.drawText(self.PANEL.left() + 28, y + 8, label)
            paint_inset(p, self._slots[key], depth=3, radius=3)
            self._paint_eye(p, key)

        box = QRect(self.PANEL.left() + 28, self.PANEL.top() + self._err_y,
                    self.PANEL.width() - 56, 24)
        if self._error:
            p.setFont(font_ui(13, 700))
            p.setPen(C_GLOW_RED)
            p.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       self._error)
        elif self._busy:
            p.setFont(font_ui(13, 700))
            p.setPen(C_GLOW)
            p.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       "正在建库…" if self._mode == "create" else "正在重新加密整库，请稍等…")
        elif self._caps:
            # 打密码时大写锁定是头号输错原因，先顶掉那行说明
            p.setFont(font_ui(13, 700))
            p.setPen(C_GLOW_RED)
            p.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       "大写锁定开着 · 主密码会被输成大写")
        else:
            p.setFont(font_ui(12))
            p.setPen(C_TEXT_OFF)
            p.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, hint)

        sep = self.PANEL.top() + self._sep_y
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(self.PANEL.left() + 28, sep, self.PANEL.right() - 28, sep)

        paint_btn(p, self.CANCEL_BTN, "取消",
                  text_color=C_TEXT_OFF if self._busy else C_TEXT_DIM,
                  font=font_ui(17, 700), state=self._btn.state("cancel"))

        paint_btn(p, self.OK_BTN, "正在处理…" if self._busy else ok_text,
                  accent=not self._busy,
                  text_color=C_GLOW if not self._busy else C_TEXT_OFF,
                  font=font_ui(17, 800), state=self._btn.state("ok"))

        p.end()
