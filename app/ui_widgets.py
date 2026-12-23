"""自绘控件：内凹按钮、保险柜门盘、仪表。

一律 QPainter 直绘 —— 没有输入框边框、没有卡片阴影、没有原生控件味。
"""
from __future__ import annotations

import math
import unicodedata
from typing import Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QRect,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from ui_theme import (
    BTN_DISABLED,
    BTN_HOVER,
    BTN_NORMAL,
    BTN_PRESSED,
    C_DANGER,
    C_DEEP,
    C_EDGE_HI,
    C_GLOW,
    C_GLOW_RED,
    C_OK,
    C_PANEL,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    C_WARN,
    btn_state,
    font_num,
    font_ui,
    paint_bevel,
    paint_btn,
    paint_disc,
    paint_gauge,
    paint_glow_dot,
    paint_glow_line,
    paint_inset,
    paint_state_key,
    paint_panel,
)


def _shift(color: QColor, delta: int) -> QColor:
    """整体加亮/压暗，保持色相。"""
    return QColor(
        max(0, min(255, color.red() + delta)),
        max(0, min(255, color.green() + delta)),
        max(0, min(255, color.blue() + delta)),
    )


# --------------------------------------------------------------------------
# 按钮状态层：全应用按钮的唯一状态源与唯一点击闸门（0.7.20）
#
# 页面只负责登记"哪个矩形是什么键、现在能不能点"，hover / pressed / disabled
# 由这里算，点击也由这里放行 —— 禁用态的键 press()/release() 一律返回 None，
# 页面拿到 None 就不可能再发信号，所以"禁用可点"这种 bug 在结构上不可能出现。
# --------------------------------------------------------------------------
class BtnLayer:
    def __init__(self) -> None:
        self._items: dict[str, list] = {}       # key -> [QRect, enabled]
        self._hover: Optional[str] = None
        self._press: Optional[str] = None

    # ---- 登记 ----
    def clear(self) -> None:
        if self._items:
            self._items.clear()
        self._hover = None
        self._press = None

    def add(self, key: str, rect: QRect, enabled: bool = True) -> None:
        self._items[key] = [QRect(rect), bool(enabled)]

    def add_many(self, items) -> None:
        """items: [(key, rect, enabled)]"""
        for key, rect, enabled in items:
            self.add(key, rect, enabled)

    # ---- 查询 ----
    def rect(self, key: str) -> Optional[QRect]:
        it = self._items.get(key)
        return QRect(it[0]) if it else None

    def keys(self) -> list[str]:
        return list(self._items.keys())

    def enabled(self, key: str) -> bool:
        it = self._items.get(key)
        return bool(it and it[1])

    def set_enabled(self, key: str, on: bool) -> None:
        it = self._items.get(key)
        if it:
            it[1] = bool(on)

    def state(self, key: str, *, enabled: Optional[bool] = None) -> str:
        """某键现在该画成哪一态。enabled 显式传入时以传入值为准。"""
        it = self._items.get(key)
        on = bool(it and it[1]) if enabled is None else bool(enabled)
        if not on:
            return BTN_DISABLED
        if self._press == key:
            return BTN_PRESSED
        if self._hover == key:
            return BTN_HOVER
        return BTN_NORMAL

    def hit(self, pos) -> Optional[str]:
        """命中的键（含禁用的，只用于画悬停提示）。后登记的优先。"""
        for key in reversed(list(self._items.keys())):
            rect, _on = self._items[key]
            if rect.contains(pos):
                return key
        return None

    def hot(self, pos) -> bool:
        """更新悬停键，返回悬停是否变化。"""
        k = self.hit(pos)
        if k != self._hover:
            self._hover = k
            return True
        return False

    def leave(self) -> bool:
        if self._hover is not None:
            self._hover = None
            return True
        return False

    # ---- 点击闸门 ----
    def press(self, pos) -> Optional[str]:
        """按下：只有启用且真的落在矩形里才返回键名，否则 None。"""
        k = self.hit(pos)
        self._press = k if (k and self.enabled(k)) else None
        return self._press

    def release(self, pos) -> Optional[str]:
        """抬起：按下的键与抬起的键是同一个、且仍启用，才算一次点击。"""
        was = self._press
        self._press = None
        if not was or not self.enabled(was):
            return None
        rect = self._items[was][0]
        return was if rect.contains(pos) else None

    def cancel(self) -> None:
        self._press = None


# --------------------------------------------------------------------------
# 内凹按钮：按下下沉 1px，释放回弹一次（OutBack 超调）
# --------------------------------------------------------------------------
class InsetButton(QWidget):
    """键帽按钮。四态走 btn_state / paint_btn，禁用时既不亮也不发 clicked。"""

    clicked = Signal()

    def __init__(self, text: str, parent: Optional[QWidget] = None,
                 width: int = 320, height: int = 48, accent: bool = False):
        super().__init__(parent)
        self._text = text
        self._accent = accent
        self._hover = False
        self._pressed = False
        self._alert = False
        self._offset = 0.0
        self.setFixedSize(width, height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

        self._anim = QVariantAnimation(self)
        self._anim.setDuration(170)
        self._anim.setEasingCurve(QEasingCurve.Type.OutBack)
        self._anim.valueChanged.connect(self._on_anim)

    def setText(self, text: str) -> None:
        self._text = text
        self.update()

    def set_alert(self, on: bool) -> None:
        """错误态：键帽里的灯管从绿转红，跟盘面同步。"""
        if self._alert != on:
            self._alert = on
            self.update()

    def _on_anim(self, value) -> None:
        self._offset = float(value)
        self.update()

    def enterEvent(self, e) -> None:
        self._hover = True
        self.update()

    def leaveEvent(self, e) -> None:
        self._hover = False
        self.update()

    def mousePressEvent(self, e) -> None:
        # 禁用态：连"按下去"的手感都不给，等于这块键不存在
        if not self.isEnabled():
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self._offset = 1.0
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        was = self._pressed
        self._pressed = False
        # 回弹：从 1 回到 0，OutBack 会先上浮再落定
        self._anim.stop()
        self._anim.setStartValue(1.0)
        self._anim.setEndValue(0.0)
        self._anim.start()
        if was and self.isEnabled() and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        state = btn_state(hover=self._hover, pressed=self._pressed,
                          enabled=self.isEnabled())
        depth = 5                                    # 键帽侧壁厚度

        # 侧壁：键帽的"厚度"，真按下时被压扁
        r = QRect(0, 0, self.width(), self.height() - depth + round(self._offset))
        p.setPen(Qt.PenStyle.NoPen)
        side = QRect(r.left() + 1, r.top() + 3, r.width() - 2, r.height() + depth - 3)
        side_grad = QLinearGradient(0, side.top(), 0, side.bottom())
        dim = state == BTN_DISABLED
        side_grad.setColorAt(0.0, QColor("#0B0D10" if dim else "#101317"))
        side_grad.setColorAt(1.0, QColor("#020304" if dim else "#040507"))
        p.setBrush(QBrush(side_grad))
        p.drawRoundedRect(side, 3, 3)

        # 顶面沿用统一四态（paint_btn 负责底板/描边/灯管/文字）
        r.setHeight(self.height() - depth + round(self._offset))
        paint_btn(p, QRect(0, 0, self.width(), r.height()), self._text,
                  state=state, accent=self._accent and not self._alert,
                  danger=self._alert, font=font_ui(21, 800), radius=3,
                  sink=self._offset)


# --------------------------------------------------------------------------
# 保险柜门：圆盘 + 中央密码 + 24 刻度
# --------------------------------------------------------------------------
class VaultDoor(QWidget):
    submitted = Signal(str)
    changed = Signal()      # 输入内容一变就通知外部（按键态跟着同步）

    def __init__(self, parent: Optional[QWidget] = None, diameter: int = 520):
        super().__init__(parent)
        self.caption = "M A S T E R   P A S S W O R D"
        self.placeholder = "输入主密码"
        self._d = diameter
        self.setFixedSize(diameter, diameter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.IBeamCursor)

        self._buf = ""
        self._rot = 0.0
        self._flash = 0.0          # 0..1 错误闪红（整盘转红）
        self._shake = 0.0          # 0..1 错误抖动包络
        self._pulse = 0.0          # 光标呼吸相位
        self._focused = False

        self._rot_anim = QVariantAnimation(self)
        self._rot_anim.setDuration(220)
        self._rot_anim.setEasingCurve(QEasingCurve.Type.OutBack)
        self._rot_anim.valueChanged.connect(self._on_rot)

        self._pulse_timer = QTimer(self)
        self._pulse_timer.timeout.connect(self._tick_pulse)
        self._pulse_timer.start(60)

        self._flash_timer = QTimer(self)
        self._flash_timer.timeout.connect(self._tick_flash)

    # ---- 外部接口 ----
    @property
    def text(self) -> str:
        return self._buf

    def clear(self) -> None:
        self._buf = ""
        self.changed.emit()
        self.update()

    def flash_error(self) -> None:
        """错误：整盘刻度转红 + 一记短促抖动，约 0.9s 回落，不清空输入。"""
        self._flash = 1.0
        self._shake = 1.0
        if not self._flash_timer.isActive():
            self._flash_timer.start(16)
        self.update()

    def _tick_flash(self) -> None:
        self._flash = max(0.0, self._flash - 0.022)
        self._shake = max(0.0, self._shake - 0.038)
        if self._flash <= 0.0 and self._shake <= 0.0:
            self._flash_timer.stop()
        self.update()

    # ---- 动画 ----
    def _on_rot(self, v) -> None:
        self._rot = float(v)
        self.update()

    def _tick_pulse(self) -> None:
        self._pulse = (self._pulse + 0.06) % (math.pi * 2)
        if self._focused:
            self.update()

    # ---- 输入 ----
    def mousePressEvent(self, e) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        self.update()

    def focusInEvent(self, e) -> None:
        self._focused = True
        self.update()

    def focusOutEvent(self, e) -> None:
        self._focused = False
        self.update()

    def keyPressEvent(self, e) -> None:
        key = e.key()
        mods = e.modifiers()

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._buf:
                self.submitted.emit(self._buf)
            return

        if key == Qt.Key.Key_Backspace:
            if self._buf:
                self._buf = self._buf[:-1]
                self.changed.emit()
                self._nudge()
            return

        if mods & Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_V:
            pasted = QApplication.clipboard().text()
            if pasted and pasted.isprintable():
                self._buf += pasted.replace("\n", "").replace("\r", "")
                self.changed.emit()
                self._nudge()
            return

        if key == Qt.Key.Key_Escape:
            self.clear()
            return

        ch = e.text()
        if ch:
            # 中文输入法下常出全角（ｄｅｍｏ１２３），NFKC 折回半角；
            # 密码保险柜来就是任意字符串，不再限制 ASCII
            norm = unicodedata.normalize("NFKC", ch)
            norm = "".join(c for c in norm if c.isprintable() and not c.isspace())
            if norm and len(self._buf) + len(norm) <= 256:
                self._buf += norm
                self.changed.emit()
                self._nudge()

    def _nudge(self) -> None:
        """输入时盘面轻转 2° 再回正。"""
        self._rot_anim.stop()
        self._rot_anim.setStartValue(0.0)
        self._rot_anim.setKeyValueAt(0.45, 2.0)
        self._rot_anim.setEndValue(0.0)
        self._rot_anim.start()
        self.update()

    # ---- 绘制 ----
    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        center = QPoint(self.width() // 2, self.height() // 2)
        radius = min(self.width(), self.height()) // 2 - 2

        # 错误抖动：整块盘左右弹一下，衰减到 0 自动停
        if self._shake > 0.004:
            p.translate(math.sin(self._shake * 42) * 9 * self._shake, 0)

        # 刻度盘会跟着旋转，盘体本身不动
        p.save()
        p.translate(center)
        p.rotate(self._rot)
        p.translate(-center)
        paint_disc(p, center, radius, alert=self._flash > 0.02)
        p.restore()

        # 错误：盘缘再叠一道红，红色随 flash 一起褪
        if self._flash > 0.02:
            p.save()
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(C_GLOW_RED.red(), C_GLOW_RED.green(),
                                 C_GLOW_RED.blue(), int(210 * self._flash)), 3))
            p.drawEllipse(center, radius - 1, radius - 1)
            p.restore()

        # 中央密码显示区：嵌进盘心的内凹板（360×64，与盘心同心）
        box_w = 360
        box_h = 64
        box = QRect(center.x() - box_w // 2, center.y() - box_h // 2, box_w, box_h)

        # 槽上方的小铭文（仪器面板语言）
        p.setFont(font_num(12, 600))
        p.setPen(QColor(150, 160, 172, 220))
        p.drawText(QRect(box.left(), box.top() - 28, box_w, 20),
                   Qt.AlignmentFlag.AlignCenter, self.caption)

        # 槽口外沿落影：让凹板看起来陷进盘心
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 110))
        p.drawRoundedRect(box.adjusted(-1, 2, 1, 4), 3, 3)

        grad = QLinearGradient(box.topLeft(), box.bottomLeft())
        grad.setColorAt(0.0, QColor("#030405"))
        grad.setColorAt(0.5, QColor("#080A0D"))
        grad.setColorAt(1.0, QColor("#171C22"))
        p.fillRect(box, QBrush(grad))
        paint_inset(p, box, depth=3, radius=3)
        # 凹板与盘面之间 1px 亮边，四角与盘心同心
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(158, 170, 184, 48), 1))
        p.drawRoundedRect(box.adjusted(0, 0, -1, -1), 3, 3)

        if not self._buf:
            # 空态：占位提示**常显**（聚焦也显示，否则空槽像块黑塑料）
            ph_font = font_ui(17, 500)
            p.setFont(ph_font)
            p.setPen(C_TEXT_DIM if self._focused else C_TEXT_OFF)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.placeholder)
            if self._focused:
                breath = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(self._pulse))
                ph_w = QFontMetrics(ph_font).horizontalAdvance(self.placeholder)
                cx = box.center().x() + ph_w // 2 + 6
                gcol = QColor(C_GLOW_RED if self._flash > 0.02 else C_GLOW)
                gcol.setAlphaF(min(1.0, breath + 0.15))
                paint_glow_line(p, cx, box.center().y() - 17, cx,
                                box.center().y() + 17, gcol, width=3, spread=11)
        else:
            self._draw_masked(p, box)

    def _draw_masked(self, p: QPainter, box: QRect) -> None:
        f = font_num(28, 700)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 12)
        p.setFont(f)
        fm = QFontMetrics(f)

        masked = "•" * len(self._buf)
        # 超过槽宽就显示尾部
        avail = box.width() - 40
        while masked and fm.horizontalAdvance(masked) > avail:
            masked = masked[1:]

        text_w = fm.horizontalAdvance(masked)
        # 光标呼吸：亮度在 40%..100% 之间缓慢起伏
        breath = 0.4 + 0.6 * (0.5 + 0.5 * math.sin(self._pulse))
        cursor_col = QColor(C_OK)
        cursor_col.setAlphaF(breath if self._focused else 0.25)

        baseline_y = box.center().y() + fm.ascent() // 2 - 2
        start_x = box.center().x() - text_w // 2

        p.setPen(C_TEXT)
        p.drawText(start_x, baseline_y, masked)

        # 竖条光标：呼吸 + 辉光，像真灯的管芯
        cx = start_x + text_w + 8
        gcol = QColor(C_GLOW_RED if self._flash > 0.02 else C_GLOW)
        gcol.setAlphaF(1.0 if self._focused else 0.3)
        paint_glow_line(p, cx, box.center().y() - 18, cx,
                        box.center().y() + 18, gcol, width=3,
                        spread=12 if self._focused else 5)


# --------------------------------------------------------------------------
# 仪表组：三个并列小表
# --------------------------------------------------------------------------
class GaugeStrip(QWidget):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedHeight(90)
        self._items: list[tuple[str, str, QColor]] = [
            ("库状态", "已锁", C_DANGER),
            ("上次备份", "—", C_TEXT_DIM),
            ("自动锁定", "—", C_TEXT_DIM),
        ]

    def set_items(self, items: list[tuple[str, str, QColor]]) -> None:
        self._items = items
        self.update()

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        n = max(1, len(self._items))
        gap = 16
        total = self.width()
        w = (total - gap * (n - 1)) // n
        for i, (label, value, col) in enumerate(self._items):
            r = QRect(i * (w + gap), 0, w, self.height())
            paint_gauge(p, r, label, value, col)


# --------------------------------------------------------------------------
# 顶部状态条
# --------------------------------------------------------------------------
class StatusBar(QWidget):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setFixedHeight(48)
        self._locked = True
        self._text = "已锁定"
        self._col = C_WARN

    def set_state(self, locked: bool, text: str, col: QColor) -> None:
        self._locked = locked
        self._text = text
        self._col = col
        self.update()

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), C_DEEP)
        paint_bevel(p, self.rect(), raised=False, radius=0)

        # 右端：一块状态键 —— 指示灯 + 同色发光字，和列表右上同款
        # 宽度跟着文字走：英文 "UNLOCKED" 比「已解锁」宽，写死 168 会被切
        try:
            from PySide6.QtGui import QFontMetrics

            tw = QFontMetrics(font_ui(18, 700)).horizontalAdvance(self._text)
            kw = max(168, tw + 44 + 24)
        except Exception:
            kw = 168
        kr = QRect(self.width() - 22 - kw, 5, kw, self.height() - 10)
        paint_state_key(p, kr, self._col, self._text, font_size=18)

        # 左端：极细品牌字
        p.setFont(font_ui(11))
        p.setPen(C_TEXT_OFF)
        p.drawText(20, self.height() // 2 + 4, "PWM VAULT")
