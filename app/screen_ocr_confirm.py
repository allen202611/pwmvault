"""OCR 识别确认面板：识别照片文字 → 字段可编辑列表 → 写入表单。

契约（与 ``ocr_extract`` 对齐）：
    available() -> (bool, 原因)
    recognize(png_bytes, lang) -> (lines, err)
    extract(type_id, lines) -> {field: {"value": str, "guess": bool}}

行为约束：
    - 识别过程用 QTimer.singleShot(0, ...) 延后跑，界面先显示「正在识别…」，不冻死。
    - 绝不静默覆盖：只有点「写入表单」才把值合并进表单，且只覆盖非空字段。
    - 任何 import / 运行异常都降级成「不可用 + 手动填」，不抛到调用方。
"""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt, Signal, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

import doc_types
from ui_theme import (
    C_DANGER,
    C_EDGE_LO,
    C_GLOW,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    C_WARN,
    font_num,
    font_ui,
    paint_btn,
    paint_glow_line,
    paint_inset,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

W, H = 760, 1340

PANEL = QRect(60, 120, 640, 1100)
PAD = 28
ROW_H = 84
LIST_TOP = 300

# 固定文案（lang_en_docui.EN 必须全覆盖）
T_UI = {
    "title": "识别确认",
    "recognizing": "正在识别…",
    "write_form": "写入表单",
    "cancel": "取消",
    "manual": "手动填",
    "guess": "猜的",
    "no_fields": "没有识别到字段",
    "line_count": "识别到 {n} 行",
    "unavailable": "本机不支持自动识别，可手动填",
    "few_text": "这张图基本没读出文字，换一张更清楚的试试",
    "raw_lines": "照片里读到的文字",
}


class OcrConfirmPanel(QWidget):
    confirmed = Signal(dict)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._type_id = ""
        self._base: dict = {}
        self._state = "idle"          # idle / recognizing / ready / unavailable
        self._reason = ""
        self._lines: list[str] = []
        self._preview = ""
        self._results: dict[str, dict] = {}
        self._edits: dict[str, QLineEdit] = {}
        self._images: list = []
        self._panel = QRect(PANEL)
        self._vis = 99                # 这次布局能放下几行（防止行钻到按钮下面）
        self.WRITE_BTN = QRect()
        self.CANCEL_BTN = QRect()
        self.MANUAL_BTN = QRect()
        self._btn = BtnLayer()
        self.setMouseTracking(True)

    # ---------------------------------------------------------------- 入口
    def start(self, type_id: str, image_png: bytes, base_values: dict) -> None:
        self._type_id = type_id or "login"
        self._base = dict(base_values or {})
        self._results = {}
        self._lines = []
        self._preview = ""
        self._reason = ""
        # 传单张 bytes 或一串 bytes 都认：证件正反面一起识别，字段合起来
        if isinstance(image_png, (list, tuple)):
            self._images = [x for x in image_png if x]
        else:
            self._images = [image_png] if image_png else []
        for ed in list(self._edits.values()):
            ed.deleteLater()
        self._edits = {}

        try:
            import ocr_extract
            ok, reason = ocr_extract.available()
        except Exception:
            ok, reason = False, T_UI["unavailable"]

        if not ok:
            self._state = "unavailable"
            self._reason = reason or T_UI["unavailable"]
            self._layout()
            self.update()
            return

        self._state = "recognizing"
        self._layout()
        self.update()
        # 延后一拍再跑 winrt 识别，先把「正在识别…」画出来
        QTimer.singleShot(0, self._run_recognize)

    def _run_recognize(self) -> None:
        try:
            import ocr_extract
            best_lines: list[str] = []
            merged: dict[str, dict] = {}
            last_err = ""
            for img in self._images or []:
                multi = getattr(ocr_extract, "recognize_multi", None)
                sets = multi(img) if multi else []
                if not sets:
                    lines, err = ocr_extract.recognize(img)
                    if err:
                        last_err = err
                        continue
                    sets = [lines]
                for lines in sets:
                    lines = [x for x in (lines or []) if isinstance(x, str)]
                    if len(lines) > len(best_lines):
                        best_lines = lines
                for key, val in (ocr_extract.extract_multi(self._type_id, sets) or {}).items():
                    if key not in merged or not str(merged[key].get("value") or ""):
                        merged[key] = val
            if last_err and not best_lines:
                self._state = "unavailable"
                self._reason = last_err or T_UI["unavailable"]
                self._layout()
                self.update()
                return
            self._lines = best_lines
            self._preview = " ".join(self._lines)
            self._results = merged
            self._state = "ready"
            self._build_rows()
        except Exception:
            self._state = "unavailable"
            self._reason = T_UI["unavailable"]
        self._layout()
        self.update()

    # ---------------------------------------------------------------- 行布局
    def _row_keys(self) -> list[str]:
        return list(self._results.keys())

    def _too_little(self) -> bool:
        """认出来的字少得可怜：八成是照片的问题，而不是这张证件没这些栏。"""
        if len(self._lines) <= 2:
            return True
        chars = sum(len((x or "").replace(" ", "").replace("\u3000", ""))
                    for x in self._lines)
        return chars < 12

    def _build_rows(self) -> None:
        for key in self._row_keys():
            res = self._results.get(key) or {}
            ed = QLineEdit(self)
            ed.setText(str(res.get("value") or ""))
            f = doc_types.field(self._type_id, key)
            secret = bool(f and f.get("secret"))
            ed.setEchoMode(QLineEdit.EchoMode.Password if secret
                           else QLineEdit.EchoMode.Normal)
            ed.setStyleSheet(
                "QLineEdit{background:transparent;border:none;color:#E6E8EB;"
                "selection-background-color:#2E7D5B;selection-color:#F2FFF8;"
                "padding:0 12px;}"
            )
            ed.setFont(font_ui(17, 600))
            self._edits[key] = ed

    def _layout(self) -> None:
        keys = self._row_keys()
        # 面板高度必须从列表的「真实底边」算。列表自 LIST_TOP 起排，
        # 只按 len(keys)*ROW_H 估会少掉顶部偏移，按钮就顶到最后几行字段上
        # （6 个字段时到期日被按钮压住、输入框掉出面板底边，就是这个原因）。
        list_bottom = LIST_TOP + 24 + len(keys) * ROW_H + 16
        content_h = (list_bottom - PANEL.top()) + 96 if keys else 260
        # 面板跟着行数收：没识别出字段时只留「原始行」那一块，不拖一屏空板
        if self._state == "ready" and not keys:
            content_h = 420
        ph = min(PANEL.height(), max(content_h, 340))
        self._panel = QRect(PANEL.left(), PANEL.top(), PANEL.width(), ph)
        btn_y = self._panel.bottom() - 76
        self.CANCEL_BTN = QRect(self._panel.left() + PAD, btn_y, 190, 56)
        self.WRITE_BTN = QRect(self.CANCEL_BTN.right() + 16, btn_y,
                               self._panel.right() - PAD - (self.CANCEL_BTN.right() + 16), 56)
        self.MANUAL_BTN = QRect(self._panel.center().x() - 110, btn_y, 220, 56)
        # 放不下的行直接不排，别让它们钻到按钮底下
        self._vis = max(1, (btn_y - 12 - (LIST_TOP + 24)) // ROW_H)
        for i, key in enumerate(keys):
            ed = self._edits.get(key)
            slot = QRect(PANEL.left() + PAD, LIST_TOP + i * ROW_H + 24,
                         PANEL.width() - PAD * 2, 50)
            if ed is not None:
                if i < self._vis:
                    ed.setGeometry(slot.adjusted(1, 1, -1, -1))
                    ed.show()
                else:
                    ed.hide()
        # 登记按钮：unavailable 态只挂手动填，其余态挂取消/写入
        self._register_btns()

    def _register_btns(self) -> None:
        self._btn.clear()
        if self._state == "unavailable":
            self._btn.add("manual", self.MANUAL_BTN)
        else:
            self._btn.add("cancel", self.CANCEL_BTN)
            self._btn.add("write", self.WRITE_BTN)

    # ---------------------------------------------------------------- 动作
    def _write(self) -> None:
        out: dict[str, str] = {}
        for key, ed in self._edits.items():
            val = ed.text().strip()
            if val:                            # 空值不覆盖用户已填的
                out[key] = val
        self.confirmed.emit(out)
        self.hide()

    def _cancel(self) -> None:
        self.hide()

    # ---------------------------------------------------------------- 事件
    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self._cancel()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._state == "ready":
                self._write()

    def mouseMoveEvent(self, e) -> None:
        if self._btn.hot(e.position().toPoint()):
            self.update()

    def leaveEvent(self, e) -> None:
        if self._btn.leave():
            self.update()

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        p = e.position().toPoint()
        key = self._btn.press(p)
        if key is None:
            return
        if key == "manual":
            self._cancel()
        elif key == "write":
            self._write()
        elif key == "cancel":
            self._cancel()

    # ---------------------------------------------------------------- 绘制
    def paintEvent(self, e) -> None:
        self._register_btns()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)
        paint_panel(p, self._panel, radius=3, base_hex="#1A1D22")

        p.setFont(font_ui(22, 800))
        p.setPen(C_TEXT)
        p.drawText(self._panel.left() + PAD, self._panel.top() + 48, T_UI["title"])

        # 顶部：行数 + 前 80 字预览（等宽小字，多了省略）
        p.setFont(font_num(13, 500))
        p.setPen(C_TEXT_DIM)
        if self._state == "recognizing":
            p.drawText(self._panel.left() + PAD, self._panel.top() + 96, T_UI["recognizing"])
        elif self._state == "unavailable":
            p.setPen(C_WARN)
            p.drawText(self._panel.left() + PAD, self._panel.top() + 96, self._reason)
        else:
            count = T_UI["line_count"].format(n=len(self._lines))
            p.drawText(PANEL.left() + PAD, PANEL.top() + 96, count)
            # 有字段时上方给一行预览；没字段时下面会完整列原文，
            # 这里再画一次就和「没有识别到字段」叠在同一块区域了
            if self._row_keys():
                p.setPen(C_TEXT_OFF)
                pw = self._panel.width() - PAD * 2
                fm = p.fontMetrics()
                preview = fm.elidedText(self._preview, Qt.TextElideMode.ElideRight, pw)
                p.drawText(QRect(self._panel.left() + PAD, self._panel.top() + 122, pw, 24),
                           Qt.AlignmentFlag.AlignLeft, preview)

        if self._state == "unavailable":
            paint_btn(p, self.MANUAL_BTN, T_UI["manual"], text_color=C_TEXT_DIM,
                      font=font_ui(17, 700), state=self._btn.state("manual"))
            p.end()
            return

        keys = self._row_keys()
        if not keys:
            # 没认出字段：先说清是「图不行」还是「字段没匹配上」，再把原文按块列出来。
            # 原来的坐标让这段文字和上方预览压在同一个 y 区间，视觉上就是两层字糊在一起。
            x = self._panel.left() + PAD
            w = self._panel.width() - PAD * 2
            faint = self._too_little()
            p.setFont(font_ui(15, 700))
            p.setPen(C_WARN if faint else C_TEXT_OFF)
            p.drawText(QRect(x, self._panel.top() + 148, w, 30),
                       Qt.AlignmentFlag.AlignLeft,
                       T_UI["few_text"] if faint else T_UI["no_fields"])
            p.setFont(font_ui(12, 600))
            p.setPen(C_TEXT_DIM)
            p.drawText(QRect(x, self._panel.top() + 182, w, 22),
                       Qt.AlignmentFlag.AlignLeft, T_UI["raw_lines"])
            p.setFont(font_num(13, 500))
            shown = int((self._panel.bottom() - 92 - (self._panel.top() + 206)) // 26)
            fm = p.fontMetrics()
            for i, line in enumerate(self._lines[:max(1, shown)]):
                p.setPen(C_TEXT_OFF)
                p.drawText(
                    QRect(x, self._panel.top() + 206 + i * 26, w, 24),
                    Qt.AlignmentFlag.AlignLeft,
                    fm.elidedText(line, Qt.TextElideMode.ElideRight, w))
        for i, key in enumerate(keys[:self._vis]):
            res = self._results.get(key) or {}
            label = doc_types.field_label(self._type_id, key)
            slot = QRect(PANEL.left() + PAD, LIST_TOP + i * ROW_H + 24,
                         PANEL.width() - PAD * 2, 50)
            label_y = slot.top() - 16
            p.setFont(font_ui(12, 600))
            p.setPen(C_TEXT_DIM)
            p.drawText(slot.left(), label_y, label)
            paint_inset(p, slot, depth=3, radius=3)
            if res.get("guess"):
                badge = QRect(slot.right() - 76, label_y - 4, 66, 22)
                paint_panel(p, badge, radius=3, base_hex="#3A2E1E")
                p.setFont(font_ui(11, 700))
                p.setPen(C_WARN)
                p.drawText(badge, Qt.AlignmentFlag.AlignCenter, T_UI["guess"])

        # 底部按钮
        paint_btn(p, self.CANCEL_BTN, T_UI["cancel"], text_color=C_TEXT_DIM,
                  font=font_ui(17, 700), state=self._btn.state("cancel"))

        paint_btn(p, self.WRITE_BTN, T_UI["write_form"], accent=True,
                  text_color=C_GLOW, font=font_ui(17, 800),
                  state=self._btn.state("write"))

        p.end()
