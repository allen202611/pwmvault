"""支持作者：一个只说事实的小面板。

三句话讲完：
1. 打赏不解锁任何功能，全功能永久免费；
2. 钱只是请作者喝咖啡，不打赏照样用；
3. 链接交给系统浏览器打开，程序自己不联网、不发请求。

界面上不出现开发说明（摘要、构建脚本之类）：用户只需要知道
「点这里能打开捐赠页」「不打赏也不影响任何功能」。

视觉口径见 docs/视觉令牌表.md：圆角 2 档、双线描边、间距 4 的倍数、
字号全部走 L_AUX / L_BODY / L_EMPH / L_SECTION 阶梯常量。
"""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import QWidget

from donate import info, split_qr
from screen_settings import (
    C_SUPPORT_GLOW,
    C_SUPPORT_SUB,
    C_SUPPORT_TITLE,
)
from ui_theme import (
    C_EDGE_LO,
    C_GLOW,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    C_WARN,
    L_AUX,
    L_BODY,
    L_EMPH,
    L_SECTION,
    font_num,
    font_ui,
    paint_btn,
    paint_inset,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

W, H = 760, 1340

# 面板内边距 T_PAD=24（4 的倍数）；模态小卡居中，不与大面板比宽。
PAD = 24
PANEL_W = 568
QR_SIZE = 220

ROW_H = 44          # 链接槽 / 主按钮等高 44（4 的倍数）
CLOSE_W, CLOSE_H = 148, 46

# 间距阶梯（4 的倍数）：T_S2=8 / T_S3=12 / T_S4=16 / T_S5=24
_GAP_QR = 24        # 正文到收款码、收款码到链接行
_GAP_ROW = 24       # 链接行到说明行
_GAP_HINT = 32      # 说明行到关闭键
_PAD_BOTTOM = 16


class SupportPanel(QWidget):
    closed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self._hover = None
        self._data = info()
        self._qr = split_qr(self._data["qr"])
        self._toast = ""
        self._btn = BtnLayer()
        self._layout()

    # ---------------------------------------------------------------- 版面
    def _has_qr(self) -> bool:
        return self._qr is not None and not self._qr.isNull()

    def _layout(self) -> None:
        """所有命中区都在这里算：画和点用的是同一套坐标。

        正文两行写到 top+188 为止，所以收款码/链接行都从 204 起往下排。
        """
        body_end = 188
        qr_h = (QR_SIZE + _GAP_QR) if self._has_qr() else 0
        h = (body_end + _GAP_QR + qr_h + ROW_H + _GAP_ROW + _GAP_HINT
             + CLOSE_H + _PAD_BOTTOM)
        top = (H - h) // 2
        self.PANEL = QRect((W - PANEL_W) // 2, top, PANEL_W, h)

        left = self.PANEL.left() + PAD
        right = self.PANEL.right() - PAD
        inner_w = right - left

        self.QR_BOX = QRect(self.PANEL.center().x() - QR_SIZE // 2,
                            self.PANEL.top() + body_end + 16, QR_SIZE, QR_SIZE)

        row_y = (self.QR_BOX.bottom() + _GAP_QR) if self._has_qr() \
            else self.PANEL.top() + body_end + 16
        self.URL_BOX = QRect(left, row_y, inner_w - 188, ROW_H)
        self.OPEN_BTN = QRect(right - 176, row_y, 176, ROW_H)
        self.HINT_Y = row_y + ROW_H + _GAP_ROW
        self.CLOSE_BTN = QRect(right - CLOSE_W, self.HINT_Y + _GAP_HINT,
                               CLOSE_W, CLOSE_H)

    def _reload(self) -> None:
        self._data = info()
        self._qr = split_qr(self._data["qr"])
        self._layout()
        self.update()

    # ---------------------------------------------------------------- 数据
    def refresh(self) -> None:
        self._reload()

    # ---------------------------------------------------------------- 事件
    def _register(self) -> None:
        self._btn.clear()
        self._btn.add("close", self.CLOSE_BTN)
        self._btn.add("open", self.OPEN_BTN, enabled=bool(self._data.get("ok")))

    def _hit(self, p) -> str | None:
        if self.CLOSE_BTN.contains(p):
            return "close"
        if self.OPEN_BTN.contains(p):
            return "open"
        if self.URL_BOX.contains(p):
            return "url"
        return None

    def mousePressEvent(self, e) -> None:
        p = e.position().toPoint()
        self._register()
        # 唯一闸门：未通过校验的入口在这里就被吃掉
        key = self._btn.press(p)
        if key == "open":
            self._open()
            return
        if key == "close":
            self.closed.emit()
            return
        if self._data.get("url") and self.URL_BOX.contains(p):
            from PySide6.QtWidgets import QApplication

            QApplication.clipboard().setText(self._data["url"])
            self._toast = "链接已复制"
            self.update()
            return
        if not self.PANEL.contains(p):
            self.closed.emit()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        p = e.position().toPoint()
        self._register()
        self._btn.hot(p)
        hit = self._hit(p)
        if hit != self._hover:
            self._hover = hit
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.closed.emit()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._open()

    def _open(self) -> None:
        url = str(self._data.get("url") or "")
        if not self._data.get("ok"):
            self._toast = "这个入口没通过校验，已停用"
            self.update()
            return
        if not url:
            self._toast = "没有可打开的链接"
            self.update()
            return
        QDesktopServices.openUrl(QUrl(url))
        self._toast = "已交给系统浏览器"
        self.update()

    # ---------------------------------------------------------------- 绘制
    def paintEvent(self, e) -> None:
        self._register()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)
        # 面板主体：T_R_PANEL=4（大面板档）
        paint_panel(p, self.PANEL, radius=4, base_hex="#1C2025")

        left = self.PANEL.left() + PAD
        right = self.PANEL.right() - PAD
        inner_w = right - left
        top = self.PANEL.top()

        # 暖色灯座 + 标题：跟设置页那条「支持作者」同一族
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 158, 87, 40))
        p.drawEllipse(left - 4, top + 34, 24, 24)
        p.setBrush(C_SUPPORT_GLOW)
        p.drawEllipse(left + 3, top + 41, 10, 10)

        p.setFont(font_ui(L_SECTION, 700))
        p.setPen(C_SUPPORT_TITLE)
        p.drawText(QRect(left + 26, top + 34, right - left - 26, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "支持作者")

        p.setFont(font_ui(L_AUX, 500))
        p.setPen(C_SUPPORT_SUB)
        p.drawText(QRect(left, top + 66, right - left, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "打赏不解锁任何功能，全功能永久免费")

        # 页头下双线：上 #33383F 1px，下 #070909 1px
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(left, top + 96, right, top + 96)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawLine(left, top + 97, right, top + 97)

        lines = [
            "这个程序不联网、不注册、不收集数据，也没有服务器要养。",
            "愿意就请我喝杯咖啡；不打赏，功能一样不少，也不催。",
        ]
        y = top + 134
        p.setFont(font_ui(L_BODY, 400))
        p.setPen(C_TEXT_DIM)
        for line in lines:
            p.drawText(QRect(left, y, inner_w, 24),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line)
            y += 28

        # 收款码（配了才占位置，没配就不留空框）
        if self._has_qr():
            # 二维码槽：T_R_SMALL=2（控件档）
            paint_inset(p, self.QR_BOX, depth=3, radius=2)
            pm = self._qr.scaled(self.QR_BOX.width() - 24, self.QR_BOX.height() - 24,
                                 Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(self.QR_BOX.center().x() - pm.width() // 2,
                         self.QR_BOX.center().y() - pm.height() // 2, pm)

        # 链接槽（点一下复制）：显示去掉 https:// 的短样子，复制出去是完整的。
        # 不用 ElideMiddle 切域名主体：放不下就退到「域名 + /…」，域名再长才右截。
        url = str(self._data.get("url") or "")
        paint_inset(p, self.URL_BOX, depth=2, radius=2)
        p.setFont(font_num(L_AUX, 400))
        p.setPen(C_TEXT_DIM if url else C_TEXT_OFF)
        shown = url.replace("https://", "").replace("http://", "").rstrip("/")
        label = shown if url else "没有捐赠链接（只放收款码也行）"
        fm = p.fontMetrics()
        slot_w = self.URL_BOX.width() - 32
        if fm.horizontalAdvance(label) <= slot_w:
            disp = label
        elif url:
            host = shown.split("/", 1)[0]
            fallback = host + "/…"
            if fm.horizontalAdvance(fallback) <= slot_w:
                disp = fallback
            else:
                disp = fm.elidedText(host, Qt.TextElideMode.ElideRight, slot_w)
        else:
            disp = fm.elidedText(label, Qt.TextElideMode.ElideRight, slot_w)
        p.drawText(QRect(self.URL_BOX.left() + 16, self.URL_BOX.top(),
                         slot_w, self.URL_BOX.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, disp)

        # 主按钮：暖色字（和设置页那条暖色支持条一套）；底板/四态走统一按钮层。
        ok = bool(self._data.get("ok"))
        paint_btn(p, self.OPEN_BTN, "打开捐赠页",
                  state=self._btn.state("open"),
                  text_color=C_SUPPORT_TITLE,
                  font=font_ui(L_EMPH, 600), radius=2)

        # 一行说明：正常态讲用法，异常态讲停用
        p.setFont(font_ui(L_AUX, 400))
        if ok:
            p.setPen(C_TEXT_OFF)
            hint = "点链接那格可复制，点按钮交给浏览器打开"
        else:
            p.setPen(C_WARN)
            hint = "这个入口没通过校验，已停用"
        p.drawText(QRect(left, self.HINT_Y, inner_w - 150, 24),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, hint)

        if self._toast:
            p.setFont(font_ui(L_AUX, 400))
            p.setPen(C_GLOW if ok else C_WARN)
            p.drawText(QRect(left, self.HINT_Y, inner_w, 24),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       self._toast)

        # 关闭：T_R_SMALL=2
        paint_btn(p, self.CLOSE_BTN, "关闭", state=self._btn.state("close"),
                  font=font_ui(L_BODY, 500), radius=2)
        p.end()
