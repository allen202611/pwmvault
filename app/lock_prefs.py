"""锁屏上的「设置」小面板：还没输主密码时也能改的东西。

只放解锁前必须能改的项：
    - 界面语言（默认中文，以前只有进了库才能改，第一次打开的人只能看英文）
    - 版本号、数据目录（出问题时报给作者看）
真正的库内设置（自动锁定、证件集、镜像目录……）要解锁后才能动，仍走设置页。
"""
from __future__ import annotations

import os

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QPushButton, QWidget

import i18n
from ui_theme import (
    C_DEEP,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    btn_qss,
    font_ui,
    paint_panel,
)

W, H = 520, 330
PANEL = QRect(0, 0, W, H)


class LockPrefs(QWidget):
    lang_changed = Signal(str)
    closed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(W, H)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

        y = 150
        self._b_zh = QPushButton("中文", self)
        self._b_zh.setGeometry(40, y, 200, 44)
        self._b_zh.setCheckable(True)
        self._b_zh.setStyleSheet(btn_qss())
        self._b_zh.clicked.connect(lambda: self._pick("zh"))

        self._b_en = QPushButton("English", self)
        self._b_en.setGeometry(256, y, 200, 44)
        self._b_en.setCheckable(True)
        self._b_en.setStyleSheet(btn_qss())
        self._b_en.clicked.connect(lambda: self._pick("en"))

        self._b_close = QPushButton("关闭", self)
        self._b_close.setGeometry(360, H - 62, 110, 40)
        self._b_close.setStyleSheet(btn_qss())
        self._b_close.clicked.connect(self._close)

        self._sync()

    # ---------- 行为 ----------
    def _pick(self, code: str) -> None:
        i18n.set_lang(code)
        self._sync()
        self.update()
        self.lang_changed.emit(code)

    def _sync(self) -> None:
        en = i18n.is_en()
        self._b_zh.setChecked(not en)
        self._b_en.setChecked(en)
        self._b_close.setText(i18n.tr("关闭"))

    def _close(self) -> None:
        self.hide()
        self.closed.emit()

    def open(self) -> None:
        self._sync()
        self.show()
        self.raise_()
        self.setFocus()
        self.update()

    # ---------- 画 ----------
    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        paint_panel(p, PANEL)
        p.fillRect(PANEL.adjusted(1, 1, -1, -1), C_DEEP)

        p.setFont(font_ui(22, 800))
        p.setPen(C_TEXT)
        p.drawText(40, 62, i18n.tr("设置"))

        p.setFont(font_ui(14, 500))
        p.setPen(C_TEXT_OFF)
        p.drawText(40, 92, i18n.tr("解锁前也能改的东西"))

        p.setFont(font_ui(14, 700))
        p.setPen(C_TEXT_DIM)
        p.drawText(40, 134, i18n.tr("界面语言"))

        # 版本 / 数据目录：出问题时直接把这两行念给作者
        p.setFont(font_ui(13, 500))
        p.setPen(C_TEXT_OFF)
        try:
            from version import DISPLAY as _v
        except Exception:
            _v = ""
        p.drawText(40, 226, f"{i18n.tr('版本')} {_v}")
        data = os.path.join(os.environ.get("LOCALAPPDATA") or "", "PwmVault")
        p.drawText(40, 250, f"{i18n.tr('数据目录')} {data}")
        p.setPen(QPen(QColor(58, 64, 72), 1))
        p.drawLine(40, 268, W - 40, 268)
