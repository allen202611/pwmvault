"""条目照片的两个自绘控件：缩略图条 + 全屏大图查看层。

不依赖 ui_widgets.py（那文件别人可能在改），配色与面板只复用 ui_theme。
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from photos import qimage, thumbnail
from ui_theme import (
    C_GLOW_RED,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    font_ui,
    paint_btn,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

# PhotoStrip 布局常量
STRIP_W = 760
STRIP_H = 132
CELL = 116
GAP = 12
CLOSE = 18

# PhotoViewer 布局常量
VIEW_W = 760
VIEW_H = 1340


class PhotoStrip(QWidget):
    """横排缩略图条：最多 5 张 116×116，第 6 格是「＋ 加照片」。"""

    add_requested = Signal()
    open_requested = Signal(int)
    delete_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._photos: list[dict] = []
        self.setFixedSize(STRIP_W, STRIP_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._btn = BtnLayer()

    def set_photos(self, photos: list) -> None:
        self._photos = list(photos or [])
        self._register()
        self.update()

    # ------------------------------------------------------------ 按钮登记
    def _register(self) -> None:
        self._btn.clear()
        n = len(self._photos)
        for i in range(n):
            self._btn.add(f"open:{i}", self._cell_rect(i))
            self._btn.add(f"delete:{i}", self._close_rect(i))
        self._btn.add("add", self._cell_rect(n))

    # ------------------------------------------------------------ 命中区
    def _cell_rect(self, i: int) -> QRect:
        x = 2 + i * (CELL + GAP)
        return QRect(x, (STRIP_H - CELL) // 2, CELL, CELL)

    def _close_rect(self, i: int) -> QRect:
        r = self._cell_rect(i)
        return QRect(r.right() - CLOSE, r.top(), CLOSE, CLOSE)

    def hit(self, pos: QPoint) -> tuple[str, int] | None:
        """返回 ("add", -1) / ("open", i) / ("delete", i)，未命中 None。"""
        n = len(self._photos)
        for i in range(n):
            if self._close_rect(i).contains(pos):
                return ("delete", i)
            if self._cell_rect(i).contains(pos):
                return ("open", i)
        if self._cell_rect(n).contains(pos):
            return ("add", -1)
        return None

    # ------------------------------------------------------------ 事件
    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        key = self._btn.press(e.position().toPoint())
        if key is None:
            return
        if key == "add":
            self.add_requested.emit()
        elif key.startswith("open:"):
            self.open_requested.emit(int(key.split(":", 1)[1]))
        elif key.startswith("delete:"):
            self.delete_requested.emit(int(key.split(":", 1)[1]))

    # ------------------------------------------------------------ 自绘
    def paintEvent(self, e) -> None:
        self._register()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        n = len(self._photos)

        if n == 0:
            r = QRect(2, 18, STRIP_W - 4, STRIP_H - 36)
            p.setPen(QPen(C_TEXT_OFF, 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 6, 6)
            p.setFont(font_ui(15, 500))
            p.setPen(C_TEXT_DIM)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "还没有照片，点右侧＋添加")
            p.end()
            return

        for i in range(n):
            r = self._cell_rect(i)
            paint_panel(p, r, radius=6, base_hex="#1B1E23", inset=True)
            pm = thumbnail(self._photos[i])
            if pm is not None and not pm.isNull():
                inner = r.adjusted(6, 6, -6, -6)
                scaled = pm.scaled(inner.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
                x = inner.left() + (inner.width() - scaled.width()) // 2
                y = inner.top() + (inner.height() - scaled.height()) // 2
                p.drawPixmap(x, y, scaled)

            # 右上角 18px 删除热区
            cr = self._close_rect(i)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(8, 10, 12, 220))
            p.drawEllipse(cr.center(), CLOSE // 2, CLOSE // 2)
            p.setPen(QPen(C_GLOW_RED, 1.6, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap))
            p.drawLine(cr.center() - QPoint(4, 4), cr.center() + QPoint(4, 4))
            p.drawLine(cr.center() + QPoint(-4, 4), cr.center() + QPoint(4, -4))

        # 第 6 格：加照片
        ar = self._cell_rect(n)
        p.setPen(QPen(C_TEXT_OFF, 1, Qt.PenStyle.DashLine))
        p.setBrush(QColor(255, 255, 255, 8))
        p.drawRoundedRect(ar.adjusted(0, 0, -1, -1), 6, 6)
        p.setPen(C_TEXT_DIM)
        p.setFont(font_ui(14, 600))
        p.drawText(ar, Qt.AlignmentFlag.AlignCenter, "＋ 加照片")
        p.end()


class PhotoViewer(QWidget):
    """全屏大图查看层：深色遮罩 + 居中按比例大图 + 翻页/关闭/删除。"""

    closed = Signal()
    deleted = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._photos: list[dict] = []
        self._index = 0
        self.setFixedSize(VIEW_W, VIEW_H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn = BtnLayer()
        self._register()

    def _register(self) -> None:
        self._btn.clear()
        self._btn.add("close", self._close_rect())
        self._btn.add("del", self._del_rect())
        self._btn.add("prev", self._prev_rect())
        self._btn.add("next", self._next_rect())

    def show_photo(self, photos: list, index: int) -> None:
        self._photos = list(photos or [])
        if self._photos:
            self._index = max(0, min(index, len(self._photos) - 1))
        else:
            self._index = 0
        self.update()

    # ------------------------------------------------------------ 命中区
    def _close_rect(self) -> QRect:
        return QRect(VIEW_W - 56, 16, 40, 40)

    def _del_rect(self) -> QRect:
        return QRect(VIEW_W - 196, 16, 130, 40)

    def _prev_rect(self) -> QRect:
        return QRect(40, VIEW_H - 108, 168, 44)

    def _next_rect(self) -> QRect:
        return QRect(VIEW_W - 208, VIEW_H - 108, 168, 44)

    def _image_rect(self) -> QRect:
        return QRect(40, 76, VIEW_W - 80, VIEW_H - 216)

    # ------------------------------------------------------------ 事件
    def _goto(self, idx: int) -> None:
        if not self._photos:
            return
        self._index = max(0, min(idx, len(self._photos) - 1))
        self.update()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.closed.emit()
        elif e.key() == Qt.Key.Key_Left:
            self._goto(self._index - 1)
        elif e.key() == Qt.Key.Key_Right:
            self._goto(self._index + 1)
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        key = self._btn.press(e.position().toPoint())
        if key is None:
            return
        if key == "close":
            self.closed.emit()
        elif key == "del":
            self.deleted.emit(self._index)
        elif key == "prev":
            self._goto(self._index - 1)
        elif key == "next":
            self._goto(self._index + 1)

    # ------------------------------------------------------------ 自绘
    def paintEvent(self, e) -> None:
        self._register()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # 深色遮罩
        p.fillRect(self.rect(), QColor(10, 12, 15, 232))

        n = len(self._photos)
        if n and 0 <= self._index < n:
            img = qimage(self._photos[self._index])
            if img is not None and not img.isNull():
                box = self._image_rect()
                scaled = img.scaled(box.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
                x = box.left() + (box.width() - scaled.width()) // 2
                y = box.top() + (box.height() - scaled.height()) // 2
                p.drawPixmap(x, y, QPixmap.fromImage(scaled))
            paint_vignette(p, self.rect(), strength=120)

        # 右上 ✕ 关闭
        cr = self._close_rect()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 170))
        p.drawRoundedRect(cr, 8, 8)
        p.setPen(QPen(C_TEXT, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(cr.center() - QPoint(7, 7), cr.center() + QPoint(7, 7))
        p.drawLine(cr.center() + QPoint(-7, 7), cr.center() + QPoint(7, -7))

        # 删除这张（危险红）
        dr = self._del_rect()
        paint_btn(p, dr, "删除这张", danger=True, font=font_ui(15, 700),
                  radius=6, state=self._btn.state("del"))

        # 底部翻页栏
        fr = QRect(0, VIEW_H - 124, VIEW_W, 124)
        paint_panel(p, fr, radius=0, base_hex="#16191D", inset=True)

        prev = self._prev_rect()
        nxt = self._next_rect()
        for r, label, key in ((prev, "‹ 上一张", "prev"),
                              (nxt, "下一张 ›", "next")):
            paint_btn(p, r, label, font=font_ui(16, 600), radius=6,
                      state=self._btn.state(key))

        # 第 n / N 张
        counter = f"第 {self._index + 1} / {n} 张" if n else "第 0 / 0 张"
        p.setFont(font_ui(17, 600))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(216, fr.top() + 12, 328, 44),
                   Qt.AlignmentFlag.AlignCenter, counter)
        p.end()
