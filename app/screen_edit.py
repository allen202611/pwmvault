"""新建 / 编辑条目面板（S1）：40+ 证件模板 + 照片 + OCR 确认写入。

对外：
    panel = EditPanel(parent)
    panel.submitted.connect(fn)     # 拿到一条完整的 entry dict
    panel.cancelled.connect(fn)
    panel.deleted.connect(str)
    panel.toast_msg.connect(fn)     # 轻提示（最多 5 张 / OCR 不可用等）

字段模板由 ``doc_types`` 给出；证件落 ``entry["doc"]``，银行卡落 ``entry["card"]``，
登录 / 笔记沿用既有顶层字段。照片跟着 ``entry["photos"]`` 走，编辑老条目不丢。
"""
from __future__ import annotations

import re
import secrets
import string

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen, QTextOption
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget)

import doc_types
import photos as photos_mod
from photos import thumbnail
from photo_widgets import PhotoStrip, PhotoViewer
from ui_theme import (
    C_DEEP,
    C_EDGE_LO,
    C_GLOW,
    C_GLOW_RED,
    C_LABEL,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    C_WARN,
    L_AUX,
    L_BODY,
    font_num,
    font_px,
    font_ui,
    btn_qss,
    paint_btn,
    paint_inset,
    paint_panel,
    paint_vignette,
)
from ui_widgets import BtnLayer

W, H = 760, 1340

PANEL = QRect(24, 150, 712, 1140)     # 150..1290：标题区 150..250，字段区从 258 起
PAD = 24
COL_W = 330
ROW_SINGLE = 96                       # ≤4 字段单列行高（标签带 26 + 槽 52 + 余量）
ROW_TWO = 96                          # >4 字段两列行高
FIELD_TOP = 258
LABEL_BAND = 24                       # 标签自己的一条带子，槽从行顶 +30 才开始
SLOT_OFFSET = 30
LOGIN_ROW = 27                        # 账号下面多出来的那行（附加登录方式）
STRIP_H = 132
PHOTO_CELLS = 6                # 5 张缩略图 + 1 格「＋ 加照片」
PHOTO_GAP = 10
PHOTO_CLOSE = 18
GAP_X = 4

# 兼容旧导出（test_expiry / screen_audit 仍按这套名字取）
FIELDS = [
    ("title", "站点 / 名称", "例：Notion", True),
    ("url", "网址", "例：https://notion.so/login", False),
    ("account", "账号", "手机号 / 邮箱 / 用户名", False),
    ("password", "密码", "留空也行，点「生成」", False),
    ("totp", "两步验证密钥", "可选：base32 密钥，或 otpauth:// 链接", False),
    ("expiresAt", "到期日", "可选：2027-01-01，写日期就会提醒你换密码", False),
    ("notes", "备注", "放一句提醒，别放密码", False),
]

TYPE_FIELDS = {
    "login": ["title", "url", "account", "password", "totp", "expiresAt", "notes", "tags"],
    "note": ["title", "notes", "expiresAt", "tags"],
    "card": ["title", "card_bank", "card_number", "card_holder",
             "card_exp", "card_cvv", "notes", "tags"],
}

CARD_FIELDS = [
    ("card_bank", "银行", "例：招商银行", False),
    ("card_number", "卡号", "12~19 位，只存本机加密库", False),
    ("card_holder", "持卡人", "卡片上的姓名", False),
    ("card_exp", "有效期", "MM/YY，例：09/28", False),
    ("card_cvv", "安全码", "卡背 3 位，始终掩码显示", False),
]

TYPE_CHOICES = [("login", "账号密码"), ("note", "安全笔记"), ("card", "银行卡")]

SIZE_POOL = string.ascii_letters + string.digits + "!#%&*+-=?@^_"

_STRENGTH_TEXT = {1: "太弱", 2: "一般", 3: "较强", 4: "很强"}

# 证件分组标题（doc_types.group → 界面小标题）
_DOC_GROUP_LABEL = {"cn": "中国大陆", "tw": "台湾地区", "intl": "国际"}
# 固定 UI 文案（lang_en_docui.EN 必须全覆盖）
T_UI = {
    "new": "新建条目",
    "edit": "编辑条目",
    "type": "类型",
    "delete": "删除",
    "delete_confirm": "确认删除",
    "cancel": "取消",
    "save": "保存",
    "gen": "生成",
    "ocr_text": "识别照片文字",
    "ocr_retry": "重新识别",
    "guess": "猜的",
    "recognizing": "正在识别…",
    "write_form": "写入表单",
    "manual": "手动填",
    "max_photos": "最多 5 张",
    "need_photo": "请先加一张照片",
    "ocr_unavailable": "本机不支持自动识别，可手动填",
    "no_match": "没有匹配的类型",
    "subtitle_new": "存进本机加密库，不联网、不上传",
    "subtitle_edit": "改完点保存，本机上立刻生效",
    "err_title": "站点 / 名称不能空着",
    "err_totp": "密钥不对：应填 base32（如 JBSWY3DPEHPK3PXP）",
    "err_card_no": "卡号要写成 12~19 位数字",
    "err_card_exp": "有效期写成 MM/YY，例：09/28",
    "err_card_cvv": "安全码是卡背 3~4 位数字",
    "err_expiry": "到期日要写成 2027-01-01 这样（或留空）",
}


def strength_of(password: str) -> int:
    """和列表屏同一套口径：长度 + 字符种类。那边只显示，这里边打边算。"""
    n = len(password or "")
    kinds = sum(1 for pat in ("[a-z]", "[A-Z]", "[0-9]", "[^A-Za-z0-9]")
                if re.search(pat, password or ""))
    score = 0
    if n >= 8:
        score += 1
    if n >= 12:
        score += 1
    if n >= 16:
        score += 1
    if kinds >= 3:
        score += 1
    return max(1, min(4, score))


class _Edit(QLineEdit):
    """透明输入框：底色和边框全由自绘槽负责，它只负责文字和光标。

    secret 字段右侧 30×30 是「眼」热区：按住临时显形，松开 / 失焦恢复掩码，
    不做开关式常显。
    """

    EYE = 30

    def __init__(self, parent: QWidget, placeholder: str, secret: bool = False):
        super().__init__(parent)
        self._secret = secret
        self.setPlaceholderText(placeholder)
        self.setEchoMode(QLineEdit.EchoMode.Password if secret
                         else QLineEdit.EchoMode.Normal)
        self.setStyleSheet(
            "QLineEdit{background:transparent;border:none;color:#E6E8EB;"
            "selection-background-color:#2E7D5B;selection-color:#F2FFF8;"
            "padding:0 42px 0 12px;}"
        )
        self.setFont(font_ui(18, 600))
        self._on_click = None

    def eye_rect(self) -> QRect:
        return QRect(self.width() - self.EYE - 6, 6, self.EYE, self.height() - 12)

    def set_on_click(self, fn) -> None:
        self._on_click = fn

    def mousePressEvent(self, e) -> None:
        pt = e.position().toPoint()
        if self._secret and self.eye_rect().contains(pt):
            self.setEchoMode(QLineEdit.EchoMode.Normal)
            e.accept()
            return
        super().mousePressEvent(e)
        if self._on_click is not None:
            self._on_click()

    def mouseReleaseEvent(self, e) -> None:
        if self._secret and self.echoMode() == QLineEdit.EchoMode.Normal:
            self.setEchoMode(QLineEdit.EchoMode.Password)
        super().mouseReleaseEvent(e)

    def focusOutEvent(self, e) -> None:
        if self._secret:
            self.setEchoMode(QLineEdit.EchoMode.Password)
        super().focusOutEvent(e)


class TypePicker(QWidget):
    """类型选择覆盖层：顶部搜索框 + 分组滚动列表，点一项选中并关闭。"""

    picked = Signal(str)
    closed = Signal()

    ROW_H = 56
    HEAD_H = 40
    VISIBLE = 8

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._filter = ""
        self._offset = 0
        self._rows: list[tuple[str, str]] = []
        self._search = QLineEdit(self)
        self._search.setPlaceholderText("搜索类型…")
        self._search.setStyleSheet(
            "QLineEdit{background:#1B1E23;border:1px solid #2E333B;border-radius:6;"
            "color:#E6E8EB;padding:0 14px;selection-background-color:#2E7D5B;}"
        )
        self._search.setFont(font_ui(17, 500))
        self._search.textChanged.connect(self._on_filter)
        self._search.setGeometry(90, 150, 580, 46)
        self.refresh()

    # ------------------------------------------------------------ 数据
    def refresh(self) -> None:
        types = doc_types.visible_types()
        self._rows = []
        common = [t for t in types if doc_types.get(t)["group"] == "common"]
        docs = [t for t in types if doc_types.get(t)["group"] != "common"]
        for t in common:
            self._rows.append(("header", doc_types.label(t)))
            self._rows.append(("item", t))
        for g in ("cn", "tw", "intl"):
            gdocs = [t for t in docs if doc_types.get(t)["group"] == g]
            if gdocs:
                self._rows.append(("header", _DOC_GROUP_LABEL[g]))
                for t in gdocs:
                    self._rows.append(("item", t))
        self._offset = max(0, min(self._offset, max(0, len(self._rows) - self.VISIBLE)))
        self.update()

    def _on_filter(self, text: str) -> None:
        self._filter = text or ""
        self._offset = 0
        self.update()

    def _match(self, key: str) -> bool:
        q = self._filter.strip().lower()
        if not q:
            return True
        t = doc_types.get(key)
        if not t:
            return False
        hay = " ".join((t["zh"], t["en"], _DOC_GROUP_LABEL.get(t["group"], ""))).lower()
        return q in hay

    def _filtered_rows(self) -> list[tuple[str, str]]:
        if not self._filter.strip():
            return self._rows
        out: list[tuple[str, str]] = []
        seen: set[str] = set()
        for kind, val in self._rows:
            if kind == "header":
                continue
            if self._match(val):
                g = doc_types.get(val)["group"]
                label = _DOC_GROUP_LABEL.get(g, "")
                if label not in seen:
                    seen.add(label)
                    out.append(("header", label))
                out.append(("item", val))
        return out

    # ------------------------------------------------------------ 命中区
    def _list_rect(self) -> QRect:
        return QRect(90, 216, 580, 960)

    def _row_rect(self, index: int) -> QRect:
        r = self._list_rect()
        y = r.top() + index * self.ROW_H - self._offset
        return QRect(r.left(), y, r.width(), self.ROW_H)

    def _row_at(self, pos) -> int:
        r = self._list_rect()
        if not r.contains(pos):
            return -1
        return int((pos.y() - r.top() + self._offset) // self.ROW_H)

    def wheelEvent(self, e) -> None:
        dy = e.angleDelta().y()
        step = self.ROW_H * 2
        self._offset = max(0, self._offset + (step if dy < 0 else -step))
        self.update()

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.closed.emit()
            self.hide()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        rows = self._filtered_rows()
        if not rows:
            return
        idx = self._row_at(e.position().toPoint())
        if 0 <= idx < len(rows):
            kind, val = rows[idx]
            if kind == "item":
                self.picked.emit(val)
                self.hide()

    # ------------------------------------------------------------ 绘制
    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)

        card = QRect(80, 120, 600, 1100)
        paint_panel(p, card, radius=4, base_hex="#1A1D22")

        p.setFont(font_ui(20, 800))
        p.setPen(C_TEXT)
        p.drawText(QRect(110, 128, 540, 30), Qt.AlignmentFlag.AlignLeft, T_UI["type"])

        rows = self._filtered_rows()
        if not rows:
            p.setFont(font_ui(15, 500))
            p.setPen(C_TEXT_OFF)
            p.drawText(self._list_rect(), Qt.AlignmentFlag.AlignCenter, T_UI["no_match"])
            p.end()
            return

        for i, (kind, val) in enumerate(rows):
            r = self._row_rect(i)
            if r.bottom() < self._list_rect().top() or r.top() > self._list_rect().bottom():
                continue
            if kind == "header":
                p.setFont(font_ui(13, 700))
                p.setPen(C_TEXT_OFF)
                p.drawText(r.adjusted(6, 0, -6, 0),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, val)
            else:
                hover = r.contains(self.mapFromGlobal(self.cursor().pos()))
                base = "#243029" if hover else "#22262C"
                paint_panel(p, r.adjusted(4, 6, -4, -6), radius=3, base_hex=base)
                p.setFont(font_ui(16, 600))
                p.setPen(C_TEXT)
                p.drawText(r.adjusted(18, 0, -18, 0),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           doc_types.label(val))
        p.end()


class UrlHintCard(QWidget):
    """名称没命中本地库时浮出来的小卡：提示你自己填网址。

    三个热区：整卡点一下 = 跳到网址框；「知道了」= 关掉。
    8 秒不动自动收起（不挡操作，也不留状态）。
    """

    picked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self._title = ""
        self._btn = BtnLayer()
        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.timeout.connect(self.hide)

    def show_for(self, title: str, anchor: QRect) -> None:
        self._title = (title or "").strip()[:12]
        par = self.parentWidget()
        max_w = (par.width() - 40) if par is not None else 520
        w, h = min(380, max_w), 132
        x = anchor.left()
        if par is not None:
            x = max(16, min(x, par.width() - w - 16))
        y = anchor.bottom() + 6
        self.setGeometry(QRect(x, y, w, h))
        self.show()
        self.raise_()
        self._t.start(14000)          # 低视力读得慢：给足 14 秒，卡片本身也不挡操作

    def _close_rect(self) -> QRect:
        return QRect(self.width() - 100, self.height() - 36, 88, 26)

    def paintEvent(self, e) -> None:            # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRect(0, 0, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor(C_WARN), 1))
        p.setBrush(QColor(26, 24, 14, 246))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(QColor(C_WARN))
        p.setFont(font_ui(15, 700))
        p.drawText(QRect(14, 9, self.width() - 28, 24),
                   int(Qt.AlignmentFlag.AlignLeft), f"本地库里没有「{self._title}」的网址")
        p.setPen(QColor(C_TEXT_DIM))
        p.setFont(font_ui(14))
        opt = QTextOption()
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        p.drawText(QRectF(14, 36, self.width() - 28, 44),
                   "点这里直接在网址框里填一个，\n例：https://example.com/login", opt)
        self._btn.clear()
        self._btn.add("close", self._close_rect())
        paint_btn(p, self._close_rect(), "知道了",
                  state=self._btn.state("close"),
                  font=font_ui(13, 400), radius=6)

    def mousePressEvent(self, e) -> None:       # noqa: N802
        p = e.position().toPoint()
        self._btn.clear()
        self._btn.add("close", self._close_rect())
        key = self._btn.press(p)
        if key == "close":
            self.hide()
            return
        self.hide()
        self.picked.emit()


class LoginDialog(QDialog):
    """一条条目的「添加登录方式」：邮箱 / 手机 / 用户名，密码共用，不在这儿再填一遍。

    第 1 行永远显示表单里填的主账号（只读），下面是已加的登录方式，可删。
    """

    def __init__(self, parent, extras: list[dict], primary: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle("添加登录方式")
        self.setMinimumWidth(520)
        # 跟保险柜一个色系：默认的系统浅色对话框在这套界面里很扎眼
        self.setStyleSheet(
            "QDialog{background:#14171B;}"
            "QLabel{color:#C9CED4;}"
            "QLineEdit,QComboBox,QListWidget{background:#0E1114;color:#E6E8EB;"
            "border:1px solid #2E333B;border-radius:4px;padding:6px 8px;font-size:14px;}"
            "QComboBox QAbstractItemView{background:#0E1114;color:#E6E8EB;"
            "selection-background-color:#1E2A24;selection-color:#4DFFA6;}"
            "QListWidget::item{padding:6px 8px;color:#E6E8EB;}"
            "QListWidget::item:selected{background:#1E2A24;color:#4DFFA6;}")
        self.items = [dict(x) for x in (extras or [])]
        self._primary = dict(primary or {})
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)

        hint = QLabel("同一条账号可以有好几种登录方式（同一个账号，用邮箱登、用手机登都行）。\n"
                      "这里只加「还能拿什么登」，密码还是表单里那一个，不用再填。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#9AA3AD;font-size:13px;")
        lay.addWidget(hint)

        self.lst = QListWidget(self)
        self.lst.setMinimumHeight(140)
        lay.addWidget(self.lst)

        row = QHBoxLayout()
        self.cb_kind = QComboBox(self)
        self.cb_kind.addItems(["自动识别", "邮箱", "手机", "用户名", "其他"])
        self.cb_kind.setMinimumWidth(120)
        self.ed_val = QLineEdit(self)
        self.ed_val.setPlaceholderText("邮箱 / 手机号 / 用户名")
        row.addWidget(self.cb_kind)
        row.addWidget(self.ed_val, 1)
        lay.addLayout(row)

        btns = QHBoxLayout()
        self.b_add = QPushButton("添加", self)
        self.b_del = QPushButton("删除选中", self)
        self.b_ok = QPushButton("完成", self)
        for _b in (self.b_add, self.b_del, self.b_ok):
            _b.setStyleSheet(btn_qss())
        btns.addWidget(self.b_add)
        btns.addWidget(self.b_del)
        btns.addStretch(1)
        btns.addWidget(self.b_ok)
        lay.addLayout(btns)

        self.b_add.clicked.connect(self._add)
        self.b_del.clicked.connect(self._del)
        self.b_ok.clicked.connect(self.accept)
        self.ed_val.returnPressed.connect(self._add)
        # 没选中可删的身份方式时，「删除选中」真走禁用态
        self.lst.currentRowChanged.connect(self._sync_del_enabled)
        self._refresh()
        self._sync_del_enabled()

    def _sync_del_enabled(self) -> None:
        self.b_del.setEnabled(self.lst.currentRow() > 0)

    def _refresh(self) -> None:
        self.lst.clear()
        import logins as _lg
        pv = str(self._primary.get("value") or "")
        head = QListWidgetItem(f"主账号（表单里填的）　{_lg.guess(pv) if pv else '未填'} · {pv or '—'}")
        head.setForeground(QColor("#8A9099"))
        head.setFlags(Qt.ItemFlag.NoItemFlags)      # 主账号只读，不参与删除
        self.lst.addItem(head)
        for it in self.items:
            row = QListWidgetItem(f"{it.get('kind') or _lg.guess(it.get('value'))}  ·  {it.get('value', '')}")
            row.setForeground(QColor("#E6E8EB"))    # 深色底上别让系统给黑字
            self.lst.addItem(row)

    def _add(self) -> None:
        val = self.ed_val.text().strip()
        if not val:
            self.ed_val.setFocus()
            return
        import logins as _lg
        kind = self.cb_kind.currentText()
        if kind in ("", "自动识别"):
            kind = _lg.guess(val)
        if any(str(x.get("value") or "") == val for x in self.items):
            self.ed_val.clear()
            return
        self.items.append({"kind": kind, "value": val})
        self.ed_val.clear()
        self.cb_kind.setCurrentIndex(0)
        self._refresh()
        self.ed_val.setFocus()

    def _del(self) -> None:
        i = self.lst.currentRow() - 1        # 第 0 行是只读的主账号
        if 0 <= i < len(self.items):
            self.items.pop(i)
            self._refresh()


class _EditPhotoStrip(PhotoStrip):
    """编辑页缩略图条：格宽按面板可用宽现算，6 格不重叠、不越界。

    photo_widgets 基类按固定 116px 格宽画；面板可用宽只有 664，照原口径
    6 格约 768px 会溢出到窗口右缘。这里重排格宽与间隔，空态虚线框 /
    加照片格也按本控件实际宽走，右侧留出 ≥16px 内边距。
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._cell: int = 101
        self._gap: int = PHOTO_GAP

    def fit_width(self, w: int) -> None:
        """按可用宽重算每格宽（6 格均分间隔），并固定条宽。"""
        self._gap = PHOTO_GAP
        self._cell = max(72, (w - 4 - PHOTO_GAP * (PHOTO_CELLS - 1)) // PHOTO_CELLS)
        self.setFixedSize(w, STRIP_H)
        self._register()          # 格宽变了，命中区要跟着重算

    def _register(self) -> None:
        """登记点击热区。

        基类在 paintEvent 里调这个，但子类重写了 paintEvent 并且当初漏了
        这一步，结果 ``_btn`` 一直是空的 —— 画面上看得见「＋ 加照片」，
        点下去 ``_btn.press()`` 返回 None，什么都不会发生。
        这里自己实现一份，顺便让空态整条都能点：空态时画的是一个大虚线框，
        只在左上角落一个 101px 热区，等于让人点空白。
        """
        self._btn.clear()
        n = len(self._photos)
        if n == 0:
            self._btn.add("add", QRect(2, 16, max(1, self.width() - 4), STRIP_H - 32))
            return
        for i in range(n):
            self._btn.add(f"open:{i}", self._cell_rect(i))
            self._btn.add(f"delete:{i}", self._close_rect(i))
        self._btn.add("add", self._cell_rect(n))

    def _cell_rect(self, i: int) -> QRect:
        x = 2 + i * (self._cell + self._gap)
        return QRect(x, (STRIP_H - self._cell) // 2, self._cell, self._cell)

    def _close_rect(self, i: int) -> QRect:
        r = self._cell_rect(i)
        return QRect(r.right() - PHOTO_CLOSE, r.top(), PHOTO_CLOSE, PHOTO_CLOSE)

    def paintEvent(self, e) -> None:
        self._register()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        n = len(self._photos)

        if n == 0:
            r = QRect(2, 18, self.width() - 4, STRIP_H - 36)
            p.setPen(QPen(C_TEXT_OFF, 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 6, 6)
            p.setFont(font_ui(L_AUX, 500))
            p.setPen(C_TEXT_DIM)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "还没有照片，点这里选一张（身份证正反面各一张）")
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

            cr = self._close_rect(i)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(8, 10, 12, 220))
            p.drawEllipse(cr.center(), PHOTO_CLOSE // 2, PHOTO_CLOSE // 2)
            p.setPen(QPen(C_GLOW_RED, 1.6, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap))
            p.drawLine(cr.center() - QPoint(4, 4), cr.center() + QPoint(4, 4))
            p.drawLine(cr.center() + QPoint(-4, 4), cr.center() + QPoint(4, -4))

        ar = self._cell_rect(n)
        p.setPen(QPen(C_TEXT_OFF, 1, Qt.PenStyle.DashLine))
        p.setBrush(QColor(255, 255, 255, 8))
        p.drawRoundedRect(ar.adjusted(0, 0, -1, -1), 6, 6)
        p.setPen(C_TEXT_DIM)
        p.setFont(font_ui(L_BODY, 600))
        p.drawText(ar, Qt.AlignmentFlag.AlignCenter, "＋ 加照片")
        p.end()


class EditPanel(QWidget):
    submitted = Signal(dict)
    cancelled = Signal()
    deleted = Signal(str)
    toast_msg = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._hover = None
        self._editing: dict | None = None
        self._draft: dict = {}
        self._armed = 0.0
        self._gen_len = 20
        self._err = ""
        self._bad = ""
        self._warn_arm = False
        self._type = "login"

        self._edits: dict[str, _Edit] = {}
        self._slots: dict[str, QRect] = {}
        self._meta: dict[str, dict] = {}
        self._toasts: list[str] = []

        self._picker: TypePicker | None = None
        self._select_popup: QWidget | None = None
        self._ocr = None
        self._viewer: PhotoViewer | None = None
        # 上一次按身份证号自动推算出来的出生日期，用来判断「这个值是自动填的、
        # 可以跟着号码一起更新」还是「用户自己改过、不许碰」
        self._birth_auto = ""

        self._strip = _EditPhotoStrip(self)
        self._strip.add_requested.connect(self._add_photos)
        self._strip.open_requested.connect(self._open_viewer)
        self._strip.delete_requested.connect(self._remove_photo)

        # 名称 → 网址 自动匹配：本地库 + 你自己条目里学过的站点
        self._hint_entries: list[dict] = []
        self._title_hooked = False
        # 多身份：除主账号外的额外身份（邮箱/手机/用户名各一套）
        self._identities: list[dict] = []
        self.ID_PLUS = QRect()        # 账号标签后面的「+」
        self._ident_row = QRect()     # 账号框下面那行附加登录方式
        self.ID_RM: list[QRect] = []  # 浮出的身份条上各自的「×」
        self._url_hint: UrlHintCard | None = None
        self._url_timer = QTimer(self)
        self._url_timer.setSingleShot(True)
        self._url_timer.timeout.connect(self._auto_url)

        # 按钮占位（坐标在 _relayout 里算）
        self.TYPE_BTN = QRect()
        self.DEL_BTN = QRect()
        self.CANCEL_BTN = QRect()
        self.OK_BTN = QRect()
        self.OCR_BTN = QRect()
        self.OCR_RETRY_BTN = QRect()
        self.GEN_BTN = QRect()
        self._btn = BtnLayer()
        self._relayout()

    # ---------------------------------------------------------------- 布局
    def _active_keys(self) -> list[str]:
        keys = [f["key"] for f in doc_types.fields(self._type)]
        if "tags" not in keys:
            keys.append("tags")
        return keys

    def _meta_field(self, key: str) -> dict:
        f = doc_types.field(self._type, key)
        if f:
            return f
        return {
            "key": key, "zh": "标签", "en": "Tags",
            "ph_zh": "逗号分隔，例：工作, 常用", "ph_en": "Comma separated",
            "kind": "text", "secret": False, "check": "", "options": [],
        }

    def _make_edit(self, key: str, f: dict) -> None:
        secret = bool(f.get("secret"))
        ed = _Edit(self, doc_types.placeholder(self._type, key), secret=secret)
        ed.returnPressed.connect(self._submit)
        if f.get("kind") == "select":
            ed.set_on_click(lambda fld=f: self._open_select(ed, fld))
        self._edits[key] = ed
        self._meta[key] = f
        if key == "title" and not self._title_hooked:
            ed.textChanged.connect(self._on_title_text)
            self._title_hooked = True
        if key == doc_types.number_field(self._type):
            ed.textChanged.connect(self._on_number_changed)

    # ------------------------------------------------- 证件号 → 出生日期
    def _on_number_changed(self, text: str) -> None:
        """身份证号填完整就把出生日期补上。

        号码里本来就带着生日，让人再照着抄一遍没道理；但也不能覆盖手填值 ——
        只有出生日期空着，或者还停在上一次自动填的那个值上，才写。
        """
        if self._type != "cn_id":
            return
        ed_birth = self._edits.get("birth")
        if ed_birth is None:
            return
        born = doc_types.birth_from_number("cn_id", text)
        cur = ed_birth.text().strip()
        if not born:
            # 号码改残了：只撤掉自己填的那份，不动手填内容
            if cur and cur == self._birth_auto:
                ed_birth.clear()
                self._birth_auto = ""
            return
        if cur and cur != self._birth_auto:
            return
        if cur == born:
            return
        ed_birth.setText(born)
        self._birth_auto = born

    # ------------------------------------------------------- 名称 → 网址
    def set_hint_entries(self, entries) -> None:
        """交给本屏一份条目清单，用来自学「名称 → 网址」。"""
        self._hint_entries = list(entries or [])

    def _on_title_text(self, _text: str) -> None:
        self._url_timer.start(420)          # 打字停顿后再算，不跟着每个字抖

    def _auto_url(self) -> None:
        ed_url = self._edits.get("url")
        ed_title = self._edits.get("title")
        if ed_url is None or ed_title is None:
            self._hide_url_hint()
            return
        if ed_url.text().strip():
            self._hide_url_hint()
            return
        title = ed_title.text().strip()
        if len(title) < 2:
            self._hide_url_hint()
            return
        import site_hints

        url, how = site_hints.suggest(title, self._hint_entries)
        if url:
            ed_url.setText(url)
            self._hide_url_hint()
            self.toast_msg.emit(f"已按名称填上网址（{'你自己存过' if how == 'learned' else '本地库'}）")
            return
        self._show_url_hint(title)

    def _show_url_hint(self, title: str) -> None:
        ed_url = self._edits.get("url")
        if ed_url is None:
            return
        if self._url_hint is None:
            self._url_hint = UrlHintCard(self)
            self._url_hint.picked.connect(lambda: self._edits["url"].setFocus())
        self._url_hint.show_for(title, ed_url.geometry())

    def _hide_url_hint(self) -> None:
        if self._url_hint is not None:
            self._url_hint.hide()

    def _relayout(self) -> None:
        active = self._active_keys()
        two = len(active) > 4
        row_h = ROW_TWO if two else ROW_SINGLE
        col_w = COL_W if two else PANEL.width() - PAD * 2

        for key in active:
            if key not in self._edits:
                self._make_edit(key, self._meta_field(key))
            else:
                self._meta[key] = self._meta_field(key)
                ed = self._edits[key]
                ed.setEchoMode(QLineEdit.EchoMode.Password
                               if self._meta[key].get("secret")
                               else QLineEdit.EchoMode.Normal)
        for key, ed in self._edits.items():
            if key not in active:
                ed.hide()

        x0 = PANEL.left() + PAD
        rows = (len(active) + 1) // 2 if two else len(active)
        # 行顶逐行累加：账号挂了附加登录方式时，那行要多让出一条（LOGIN_ROW），
        # 下面的字段整体下移，不会压到"另有几种登录方式"那一排上。
        row_keys: dict[int, list[str]] = {}
        for i, key in enumerate(active):
            col = 0 if (not two or i < rows) else 1
            row = i if col == 0 else i - rows
            row_keys.setdefault(row, []).append(key)
        tops: dict[int, int] = {}
        y = FIELD_TOP
        for r in range(rows):
            tops[r] = y
            extra = LOGIN_ROW if any(
                k == "account" and self._identities for k in row_keys.get(r, [])) else 0
            y += row_h + extra
        for i, key in enumerate(active):
            col = 0 if (not two or i < rows) else 1
            row = i if col == 0 else i - rows
            x = x0 + col * (COL_W + GAP_X)
            slot = QRect(x, tops[row] + SLOT_OFFSET, col_w, 52)
            self._slots[key] = slot
            ed = self._edits[key]
            ed.setGeometry(slot.adjusted(1, 1, -1, -1))
            ed.show()

        # 旧口径别名：login/note 的 expiry 槽同时挂在 expiresAt 名下
        self._edits.pop("expiresAt", None)
        self._slots.pop("expiresAt", None)
        if self._type in ("login", "note") and "expiry" in self._edits:
            self._edits["expiresAt"] = self._edits["expiry"]
            self._slots["expiresAt"] = self._slots["expiry"]

        field_bottom = y          # 最后一行（含可能的登录方式行）的底部
        strip_y = field_bottom + 14
        strip_w = PANEL.width() - PAD * 2
        self._strip.fit_width(strip_w)
        self._strip.setGeometry(PANEL.left() + PAD, strip_y, strip_w, STRIP_H)

        ocr_y = strip_y + STRIP_H + 16
        self.OCR_BTN = QRect(PANEL.left() + PAD, ocr_y, 220, 40)
        self.OCR_RETRY_BTN = QRect(self.OCR_BTN.right() + 16, ocr_y, 220, 40)

        btn_y = ocr_y + 40 + 16
        self.CANCEL_BTN = QRect(PANEL.left() + PAD, btn_y, 190, 56)
        self.OK_BTN = QRect(self.CANCEL_BTN.right() + 16, btn_y,
                            PANEL.right() - PAD - (self.CANCEL_BTN.right() + 16), 56)
        self.TYPE_BTN = QRect(PANEL.left() + PAD, 196, 320, 40)
        self.DEL_BTN = QRect(PANEL.right() - PAD - 108, 196, 108, 40)
        # 密码强度条 / 生成键（login 密码槽右侧）
        pw = self._slots.get("password")
        if pw is not None:
            self.GEN_BTN = QRect(pw.right() - 92, pw.top() - 2, 92, 52)
        else:
            self.GEN_BTN = QRect()

    # ---------------------------------------------------------------- 类型
    def set_type(self, t: str) -> None:
        if not doc_types.exists(t):
            t = "login"
        if t == self._type:
            return
        self._type = t
        self._warn_arm = False
        self._bad = ""
        self._err = ""
        self._relayout()
        self.update()

    def _set_type(self, t: str) -> None:
        self.set_type(t)

    # ---------------------------------------------------------------- 数据
    def reset(self) -> None:
        self._editing = None
        self._draft = {}
        self._warn_arm = False
        self._err = ""
        self._bad = ""
        self._type = "login"
        self._hide_url_hint()
        self._title_hooked = False
        for ed in list(self._edits.values()):
            # 只 deleteLater() 不够：它排到事件循环才真删，中途这些空框还挂在面板上，
            # 会和下一套字段在同一个矩形里叠着画（占位符糊在值上）。先摘父、再隐藏。
            try:
                ed.hide()
                ed.setParent(None)
            except Exception:
                pass
            ed.deleteLater()
        self._edits = {}
        self._slots = {}
        self._meta = {}
        self._identities = []
        self.ID_RM = []
        self._relayout()
        self._strip.set_photos([])
        self._birth_auto = ""
        self.update()

    def set_entry(self, entry: dict | None) -> None:
        """编辑已有条目：把值填回表单，保存时保留 id / createdAt / history。"""
        self.reset()
        if not entry:
            return
        self._editing = dict(entry)
        self._draft = dict(entry)
        t = entry.get("template") or "login"
        if not doc_types.exists(t):
            t = "login"
        self._type = t
        self._relayout()

        vals = doc_types.doc_values(entry)
        for key in self._active_keys():
            ed = self._edits.get(key)
            if ed is None:
                continue
            ed.setText(str(vals.get(key) or ""))
        # login/note 的顶层字段兜底（doc_values 已覆盖，这里防老库缺键）
        if self._type in ("login", "note"):
            if "title" in self._edits:
                self._edits["title"].setText(str(entry.get("title") or ""))
            if "account" in self._edits:
                self._edits["account"].setText(str(entry.get("account") or ""))
            if "password" in self._edits:
                self._edits["password"].setText(str(entry.get("password") or ""))
            if "notes" in self._edits:
                self._edits["notes"].setText(str(entry.get("notes") or ""))
        self._strip.set_photos(self._draft.get("photos") or [])
        # 登录方式：主账号是表单里的账号框，这里只装"还能拿什么登"
        try:
            import logins as _lg
            self._identities = list(_lg.extras(entry))
        except Exception:
            self._identities = []
        self.update()

    def focus_first(self) -> None:
        ed = self._edits.get("title") or next(iter(self._edits.values()), None)
        if ed is not None:
            ed.setFocus()

    def values(self) -> dict:
        return {k: ed.text().strip() for k, ed in self._edits.items()}

    @staticmethod
    def _parse_tags(raw: str) -> list[str]:
        """逗号 / 顿号 / 空格分隔去重，保留原顺序。"""
        parts = re.split(r"[，,、\s]+", str(raw or ""))
        out: list[str] = []
        for p in parts:
            p = p.strip()
            if p and p not in out:
                out.append(p)
        return out

    def _doc_vals(self, v: dict) -> dict:
        """给 title_for 用的取值字典：holder/number 字段名按类型映射。"""
        out = dict(v)
        hf = doc_types.holder_field(self._type)
        nf = doc_types.number_field(self._type)
        if hf and hf in out:
            out.setdefault("holder", out[hf])
        if nf and nf in out:
            out.setdefault("number", out[nf])
        return out

    def _build_entry(self) -> dict:
        from datetime import datetime

        v = self.values()
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        t = self._type
        entry = dict(self._draft)      # 打底：photos / id / createdAt / history 都保住

        if t in ("login", "note"):
            title = v.get("title") or doc_types.title_for(t, self._doc_vals(v))
            url = v.get("url", "")
            targets = []
            if url:
                host = url.split("//")[-1].split("/")[0]
                if host:
                    targets.append({"type": "domain", "value": host})
            try:
                from totp import is_valid_secret, parse_secret
            except Exception:
                is_valid_secret, parse_secret = (lambda _r: True), (lambda r: (r or "").strip())
            raw_totp = v.get("totp", "").strip()
            totp_norm = parse_secret(raw_totp) if raw_totp else ""
            if raw_totp and not is_valid_secret(raw_totp):
                totp_norm = raw_totp

            try:
                from expiry import parse_day
                _d = parse_day(v.get("expiry") or v.get("expiresAt") or "")
            except Exception:
                _d = None

            entry.update({
                "id": entry.get("id") or secrets.token_hex(6),
                "title": title,
                "template": t,
                "account": v.get("account", ""),
                "password": v.get("password", ""),
                "url": url,
                "targets": targets,
                "notes": v.get("notes", ""),
                "totp": totp_norm,
                "expiresAt": _d.isoformat() if _d else "",
                "updatedAt": now,
            })
            entry["tags"] = self._parse_tags(v.get("tags", ""))
            entry.pop("card", None)
            entry.pop("doc", None)
            # 登录方式：主账号就是上面填的账号，其余从「+」加进来（共用这个密码）
            try:
                import logins as _lg
                _lg.apply(entry, self._identities)
            except Exception:
                pass

        elif t == "card":
            entry["template"] = "card"
            entry["card"] = {
                "bank": v.get("card_bank", ""),
                "number": re.sub(r"\s+", "", v.get("card_number", "")),
                "holder": v.get("card_holder", ""),
                "exp": v.get("card_exp", ""),
                "cvv": v.get("card_cvv", ""),
            }
            entry["cardType"] = v.get("card_type", "")
            entry["title"] = v.get("title") or doc_types.title_for(t, self._doc_vals(v))
            entry["notes"] = v.get("notes", "")
            entry["tags"] = self._parse_tags(v.get("tags", ""))
            # 卡号 / CVV 绝不进账号、密码、备注这些会被搜索或填充的字段
            entry["account"] = ""
            entry["password"] = ""
            entry["totp"] = ""
            entry["expiresAt"] = ""
            entry.pop("doc", None)

        else:
            doc: dict[str, str] = {}
            for key in self._active_keys():
                if key == "tags":
                    continue
                raw = v.get(key, "")
                doc[key] = doc_types.parse_date(t, key, raw)
            entry["template"] = t
            entry["doc"] = doc
            ef = doc_types.expiry_field(t)
            exp_raw = doc.get(ef, "")
            entry["expiresAt"] = doc_types.parse_date(t, ef, exp_raw) if exp_raw else ""
            entry["title"] = v.get("title") or doc_types.title_for(t, doc)
            entry["tags"] = self._parse_tags(v.get("tags", ""))
            entry.pop("card", None)

        entry.setdefault("excludes", [])
        entry.setdefault("fields", [])
        entry.setdefault("tags", [])
        entry.setdefault("fav", False)
        entry.setdefault("expiresAt", "")
        entry.setdefault("createdAt", now)
        entry.setdefault("lastUsedAt", None)
        entry.setdefault("deletedAt", None)
        entry.setdefault("history", [])
        return entry

    # ---------------------------------------------------------------- 动作
    def set_gen_len(self, n: int) -> None:
        try:
            n = int(n)
        except Exception:
            n = 20
        self._gen_len = n if n in (12, 16, 20, 24, 32) else 20

    def _gen_password(self, n: int | None = None) -> None:
        n = int(n or getattr(self, "_gen_len", 20))
        while True:
            pwd = "".join(secrets.choice(SIZE_POOL) for _ in range(n))
            if (any(c.islower() for c in pwd) and any(c.isupper() for c in pwd)
                    and any(c.isdigit() for c in pwd)):
                break
        ed = self._edits.get("password")
        if ed is None:
            return
        ed.setText(pwd)
        ed.setEchoMode(QLineEdit.EchoMode.Normal)
        ed.setCursorPosition(len(pwd))

    def _toast(self, msg: str) -> None:
        self._toasts.append(str(msg))
        self.toast_msg.emit(str(msg))

    def _submit(self) -> None:
        v = self.values()
        t = self._type

        # ---- 旧口径硬拦（老条目结构 / TOTP / 银行卡格式 / 到期日解析）----
        if t in ("login", "note"):
            if not v.get("title", "").strip():
                self._edits["title"].setFocus()
                self._err = T_UI["err_title"]
                self._bad = "title"
                self.update()
                return
        if t == "login":
            raw_totp = v.get("totp", "").strip()
            if raw_totp:
                try:
                    from totp import is_valid_secret
                except Exception:
                    is_valid_secret = lambda _r: True     # noqa: E731
                if not is_valid_secret(raw_totp):
                    self._edits["totp"].setFocus()
                    self._err = T_UI["err_totp"]
                    self._bad = "totp"
                    self.update()
                    return
        if t == "card":
            card_no = re.sub(r"\s+", "", v.get("card_number", ""))
            if card_no and not re.fullmatch(r"\d{12,19}", card_no):
                self._edits["card_number"].setFocus()
                self._err = T_UI["err_card_no"]
                self._bad = "card_number"
                self.update()
                return
            card_exp = v.get("card_exp", "").strip()
            if card_exp and not re.fullmatch(r"\d{2}/\d{2}", card_exp):
                self._edits["card_exp"].setFocus()
                self._err = T_UI["err_card_exp"]
                self._bad = "card_exp"
                self.update()
                return
            card_cvv = v.get("card_cvv", "").strip()
            if card_cvv and not re.fullmatch(r"\d{3,4}", card_cvv):
                self._edits["card_cvv"].setFocus()
                self._err = T_UI["err_card_cvv"]
                self._bad = "card_cvv"
                self.update()
                return
        if t in ("login", "note"):
            raw_exp = v.get("expiry") or v.get("expiresAt") or ""
            if raw_exp.strip():
                from expiry import parse_day
                if parse_day(raw_exp) is None:
                    self._edits["expiresAt"].setFocus()
                    self._err = T_UI["err_expiry"]
                    self._bad = "expiresAt"
                    self.update()
                    return

        # ---- doc_types 校验：只警告不拦死，错一次确认（第二次点才真存）----
        # tags 是自由标签（逗号分隔），不参与证件号 / 格式校验。
        warns: list[tuple[str, str]] = []
        for key in self._active_keys():
            if key == "tags":
                continue
            ok, reason = doc_types.check_value(t, key, v.get(key, ""))
            if not ok:
                warns.append((key, reason))
        if warns:
            key, reason = warns[0]
            if not self._warn_arm:
                self._warn_arm = True
                self._bad = key
                self._err = reason or T_UI["no_match"]
                self.update()
                return
            # 第二次点：警告过了，照存
        self._warn_arm = False
        self._err = ""
        self._bad = ""
        self.submitted.emit(self._build_entry())

    def _delete(self) -> None:
        if not self._editing:
            return
        import time

        if time.time() < self._armed:
            self.deleted.emit(self._editing["id"])
            return
        self._armed = time.time() + 3.0       # 3 秒内再点一次才真删
        self.update()

    # ---------------------------------------------------------------- 选择弹窗
    def _open_identities(self) -> None:
        """「+」：给这条账号加别的登录方式（邮箱/手机/用户名），密码共用。"""
        ed = self._edits.get("account")
        primary = {"value": ed.text().strip() if ed is not None else ""}
        dlg = LoginDialog(self, self._identities, primary)
        dlg.exec()
        self._identities = list(dlg.items)          # 取消也保留已加的，避免白填
        self._relayout()                            # 加了就多让出一行，下面的字段一起下移
        self.update()
        if self._identities:
            self.toast_msg.emit(f"另有 {len(self._identities)} 种登录方式，保存后生效")

    def _open_select(self, ed: _Edit, f: dict) -> None:
        options = f.get("options") or []
        if not options:
            return
        if self._select_popup is not None:
            self._select_popup.hide()
        from PySide6.QtWidgets import QListWidget, QListWidgetItem

        pop = QWidget(self, Qt.WindowType.Popup)
        pop.setStyleSheet("background:#1B1E23;border:1px solid #2E333B;border-radius:6;")
        lst = QListWidget(pop)
        lst.setStyleSheet(
            "QListWidget{background:transparent;border:none;color:#E6E8EB;}"
            "QListWidget::item{padding:10px 14px;}"
            "QListWidget::item:selected{background:#243029;color:#4DFFA6;}"
        )
        lst.setFont(font_ui(16, 500))
        for opt in options:
            QListWidgetItem(str(opt), lst)
        h = min(8, len(options)) * 38 + 4
        lst.setGeometry(2, 2, ed.width() - 4, h - 4)
        pop.setGeometry(ed.mapToParent(ed.rect().bottomLeft()))
        pop.resize(ed.width(), h)

        def _pick(item: QListWidgetItem) -> None:
            ed.setText(item.text())
            pop.hide()

        lst.itemClicked.connect(_pick)
        self._select_popup = pop
        pop.show()
        pop.setFocus()

    # ---------------------------------------------------------------- 类型选择覆盖层
    def _open_picker(self) -> None:
        if self._picker is None:
            self._picker = TypePicker(self)
            self._picker.picked.connect(self._on_picked)
            self._picker.closed.connect(self._close_picker)
        self._picker.refresh()
        self._picker.setGeometry(0, 0, W, H)
        self._picker.show()
        self._picker.raise_()

    def _on_picked(self, t: str) -> None:
        self.set_type(t)
        self._close_picker()

    def _close_picker(self) -> None:
        if self._picker is not None:
            self._picker.hide()

    # ---------------------------------------------------------------- 照片
    def _add_photos(self) -> None:
        try:
            paths, _ = QFileDialog.getOpenFileNames(
                self, "选择照片", "",
                "图片文件 (*.jpg *.jpeg *.png *.bmp *.webp *.heic)")
        except Exception:
            paths = []
        if not paths:
            return
        keep = False
        try:
            import i18n
            keep = bool(i18n.get_pref("photoKeepOriginal", False))
        except Exception:
            keep = False
        for path in paths:
            if photos_mod.photo_count(self._draft) >= photos_mod.MAX_PHOTOS:
                self._toast(T_UI["max_photos"])
                break
            ok, msg = photos_mod.add_photo(self._draft, path, keep_original=keep)
            if not ok:
                self._toast(msg or T_UI["max_photos"])
        self._strip.set_photos(self._draft.get("photos") or [])
        self.update()
        self._auto_ocr()          # 证件类：照片一进来就照着识别结果填

    def _open_viewer(self, idx: int) -> None:
        photos = self._draft.get("photos") or []
        if not photos:
            return
        if self._viewer is None:
            self._viewer = PhotoViewer(self)
            self._viewer.closed.connect(self._close_viewer)
            self._viewer.deleted.connect(self._viewer_delete)
        self._viewer.show_photo(photos, idx)
        self._viewer.setGeometry(0, 0, W, H)
        self._viewer.show()
        self._viewer.raise_()

    def _remove_photo(self, idx: int) -> None:
        photos_mod.remove_photo(self._draft, idx)
        self._strip.set_photos(self._draft.get("photos") or [])
        self.update()

    def _viewer_delete(self, idx: int) -> None:
        photos_mod.remove_photo(self._draft, idx)
        self._strip.set_photos(self._draft.get("photos") or [])
        if self._viewer is not None:
            self._viewer.show_photo(self._draft.get("photos") or [], idx)
        self.update()

    def _close_viewer(self) -> None:
        if self._viewer is not None:
            self._viewer.hide()

    # ---------------------------------------------------------------- OCR
    def _auto_ocr(self) -> None:
        """加完照片直接识别回填，不再让人多点两下。

        只在证件类上做：登录 / 笔记的 ocr 口径是 generic，猜出来的东西
        写进密码框只会添乱，那边留着人工点「识别照片文字」。
        识别放 QTimer 里延后一拍，先把缩略图和「正在识别」画出来，界面不白屏。
        """
        if doc_types.ocr_type(self._type) == "generic":
            return
        photos = self._draft.get("photos") or []
        if not photos:
            return
        try:
            import ocr_extract

            ok, why = ocr_extract.available()
        except Exception:
            return
        if not ok:
            # 以前这里是静默返回，用户只看到「照片加上了但没填」，
            # 根本不知道是识别不可用还是识别不出来
            self._toast(why or T_UI["ocr_unavailable"])
            return
        imgs = []
        for _p in photos:
            try:
                imgs.append(photos_mod.decode(_p))
            except Exception:
                continue
        if not imgs:
            return
        self._toast(T_UI["recognizing"])
        QTimer.singleShot(60, lambda: self._auto_ocr_run(imgs))

    def _auto_ocr_run(self, imgs: list) -> None:
        """识别结果只补空字段。

        已经手填的一律不动，识别错的也别写进去 —— 证件号先过本地校验，
        不通过就丢掉（错号连带着会算错生日）。
        """
        try:
            import ocr_extract

            merged: dict[str, dict] = {}
            multi = getattr(ocr_extract, "recognize_multi", None)
            for img in imgs or []:
                # 一张图给多组候选（原图 + 灰度拉伸）再合并：
                # 正面那张原图只吐出两个碎字，拉伸后反而读全了号码和姓名
                sets = multi(img) if multi else []
                if not sets:
                    lines, err = ocr_extract.recognize(img)
                    if err:
                        continue
                    sets = [lines]
                for _k, _v in (ocr_extract.extract_multi(self._type, sets) or {}).items():
                    if _k not in merged or not str(merged[_k].get("value") or "").strip():
                        merged[_k] = _v
        except Exception:
            return
        nf = doc_types.number_field(self._type)
        filled = 0
        names: list[str] = []
        for key, info in merged.items():
            val = str((info or {}).get("value") or "").strip()
            if not val:
                continue
            ed = self._edits.get(key)
            if ed is None or ed.text().strip():
                continue
            if key == nf:
                ok, _msg = doc_types.check_value(self._type, key, val)
                if not ok:
                    continue
            ed.setText(val)
            filled += 1
            names.append(doc_types.field_label(self._type, key))
        if filled:
            self._toast(f"已按照片填入 {filled} 项：{'、'.join(names)}，请核对")
        else:
            self._toast("照片里没认出可填内容，可手动填")
        self.update()

    def _open_ocr(self, retry: bool = False) -> None:
        photos = self._draft.get("photos") or []
        if not photos:
            self._toast(T_UI["need_photo"])
            return
        try:
            import ocr_extract
            ok, reason = ocr_extract.available()
        except Exception:
            ok, reason = False, T_UI["ocr_unavailable"]
        if not ok:
            self._toast(reason or T_UI["ocr_unavailable"])
            return
        imgs = []
        for _p in photos:
            try:
                imgs.append(photos_mod.decode(_p))
            except Exception:
                continue
        if not imgs:
            self._toast(T_UI["need_photo"])
            return
        try:
            from screen_ocr_confirm import OcrConfirmPanel
        except Exception:
            self._toast(T_UI["ocr_unavailable"])
            return
        if self._ocr is None:
            self._ocr = OcrConfirmPanel(self)
            self._ocr.confirmed.connect(self._apply_ocr)
        self._ocr.start(self._type, imgs, self.values())
        self._ocr.setGeometry(0, 0, W, H)
        self._ocr.show()
        self._ocr.raise_()

    def _apply_ocr(self, vals: dict) -> None:
        for key, val in (vals or {}).items():
            if not val:
                continue
            ed = self._edits.get(key)
            if ed is not None:
                ed.setText(val)
        self.update()

    # ---------------------------------------------------------------- 按钮层
    def _register_buttons(self) -> None:
        self._btn.clear()
        if not self.GEN_BTN.isNull():
            self._btn.add("gen", QRect(self.GEN_BTN))
        self._btn.add("cancel", QRect(self.CANCEL_BTN))
        self._btn.add("ok", QRect(self.OK_BTN))
        self._btn.add("type", QRect(self.TYPE_BTN))
        if not self.ID_PLUS.isNull():
            self._btn.add("id_plus", QRect(self.ID_PLUS))
        self._btn.add("del", QRect(self.DEL_BTN), enabled=bool(self._editing))
        photos = self._draft.get("photos") or []
        if photos and not self.OCR_BTN.isNull():
            self._btn.add("ocr", QRect(self.OCR_BTN))
        if photos and not self.OCR_RETRY_BTN.isNull():
            self._btn.add("ocr_retry", QRect(self.OCR_RETRY_BTN))

    # ---------------------------------------------------------------- 事件
    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._submit()

    def mousePressEvent(self, e) -> None:
        p = e.position().toPoint()
        self._register_buttons()
        # 唯一闸门：禁用的键在这里就被吃掉，下面只分发启用态
        key = self._btn.press(p)
        if key == "gen":
            self._gen_password()
            return
        if key == "cancel":
            self.cancelled.emit()
            return
        if key == "ok":
            self._submit()
            return
        if key == "del":
            self._delete()
            return
        if key == "type":
            self._open_picker()
            return
        if key == "id_plus":
            self._open_identities()
            return
        if key == "ocr":
            self._open_ocr()
            return
        if key == "ocr_retry":
            self._open_ocr(retry=True)
            return
        # 非按钮：身份整行 / 面板外关闭
        if getattr(self, "_ident_row", QRect()).contains(p):
            self._open_identities()
            return
        if not PANEL.contains(p):
            self.cancelled.emit()

    def mouseMoveEvent(self, e) -> None:
        p = e.position().toPoint()
        self._register_buttons()
        self._btn.hot(p)
        key = None
        if self.GEN_BTN.contains(p):
            key = "gen"
        elif self.TYPE_BTN.contains(p):
            key = "type"
        elif getattr(self, "ID_PLUS", QRect()).contains(p):
            key = "id_plus"
        elif getattr(self, "_ident_row", QRect()).contains(p):
            key = "id_plus"
        elif self.OK_BTN.contains(p):
            key = "ok"
        if key != self._hover:
            self._hover = key
            self.setCursor(Qt.CursorShape.PointingHandCursor if key
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    # ---------------------------------------------------------------- 绘制
    def _paint_ident_row(self, p: QPainter, rect: QRect) -> None:
        """账号框下面那行：已加的登录方式各来一枚小卡片（点一下回去改）。"""
        fm = QFontMetrics(font_px(13, 500))
        x = rect.left()
        for it in self._identities:
            kind = str(it.get("kind") or "")
            val = str(it.get("value") or "")
            text = f"{kind}·{val}" if kind else val
            w = min(rect.right() - x + 1, fm.horizontalAdvance(text) + 22)
            if w < 48:
                break
            chip = QRect(x, rect.top(), w, rect.height())
            p.setPen(QPen(QColor("#3E4A42"), 1))
            p.setBrush(QColor("#20272C"))
            p.drawRoundedRect(chip, 4, 4)
            p.setFont(font_px(13, 500))
            p.setPen(QColor("#C3D2C9"))
            p.drawText(chip.adjusted(10, 0, -8, 0),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(text, Qt.TextElideMode.ElideRight, max(10, w - 18)))
            x = chip.right() + 6

    def paintEvent(self, e) -> None:
        self._register_buttons()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)

        # 面板高度跟着内容走：字段少的类型不该拖一条 1000px 的空板。
        # 0.7.19：登录/备注类原来强行拉满 1140，底下留一大片空板，正是用户说的
        # "看着草率"，现在所有类型一律收到"最后一个按钮 + 28"。
        panel = QRect(PANEL.left(), PANEL.top(), PANEL.width(),
                      max(560, self.OK_BTN.bottom() + 28 - PANEL.top()))
        paint_panel(p, panel, radius=3, base_hex="#1A1D22")

        # 标题
        p.setFont(font_ui(22, 800))
        p.setPen(C_TEXT)
        p.drawText(PANEL.left() + PAD, PANEL.top() + 40,
                   T_UI["edit"] if self._editing else T_UI["new"])
        # 副标题位置兼做错误 / 警告行
        p.setFont(font_ui(12, 700 if self._err else 400))
        p.setPen(C_WARN if self._err else C_TEXT_OFF)
        p.drawText(PANEL.left() + PAD, PANEL.top() + 72,
                   self._err or (T_UI["subtitle_edit"] if self._editing
                                 else T_UI["subtitle_new"]))

        # 类型按钮：当前类型名 + 右侧 ▾（底板/四态走统一层，文字保持左标签+右箭头）
        paint_btn(p, self.TYPE_BTN, "", state=self._btn.state("type"),
                  font=font_ui(16, 700), radius=3)
        p.setFont(font_ui(16, 700))
        p.setPen(C_GLOW)
        p.drawText(self.TYPE_BTN.adjusted(16, 0, -40, 0),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   doc_types.label(self._type))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(self.TYPE_BTN.right() - 36, self.TYPE_BTN.top(), 30,
                         self.TYPE_BTN.height()),
                   Qt.AlignmentFlag.AlignCenter, "▾")

        # 编辑模式右上角「删除」（点两次才生效）
        if self._editing:
            import time
            armed = time.time() < self._armed
            paint_btn(p, self.DEL_BTN,
                      T_UI["delete_confirm"] if armed else T_UI["delete"],
                      danger=True, accent=armed, state=self._btn.state("del"),
                      font=font_ui(14, 700), radius=2)

        # 字段：标签 + 凹槽
        active = self._active_keys()
        self._ident_row = QRect()
        for key in active:
            f = self._meta.get(key) or self._meta_field(key)
            label = doc_types.field_label(self._type, key)
            slot = self._slots[key]
            # 标签单独占一条 24px 的带子（行顶 .. 行顶+24），槽从 +30 起，
            # 字号固定 15px（font_px 不吃全局放大），基线垂直居中——
            # 这样标签永远不会顶进上一行的框里。
            lab = QRect(slot.left(), slot.top() - SLOT_OFFSET + 1,
                        slot.width(), LABEL_BAND - 2)
            p.setFont(font_px(16, 700))
            p.setPen(C_LABEL)
            p.drawText(lab, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       label)

            # 账号后面挂个「+」：紧贴"账号"两个字右边（不在字段右上角）。
            if key == "account" and self._type == "login":
                fm_lb = QFontMetrics(font_px(16, 700))
                _lx = lab.left() + fm_lb.horizontalAdvance(label) + 8
                self.ID_PLUS = QRect(_lx, lab.center().y() - 11, 22, 22)
                paint_btn(p, self.ID_PLUS, "+", state=self._btn.state("id_plus"),
                          font=font_px(16, 700), radius=5)

                # 加过登录方式：账号框下面单独排一行小卡片，看得见加了什么
                if self._identities:
                    self._ident_row = QRect(slot.left(), slot.bottom() + 5,
                                            slot.width(), LOGIN_ROW - 5)
                    self._paint_ident_row(p, self._ident_row)

            # login 密码行：边打边给强度
            if key == "password":
                pwd = self._edits["password"].text()
                if pwd:
                    lv = strength_of(pwd)
                    seg_x = slot.right() - 122
                    for i2 in range(4):
                        seg = QRect(seg_x + i2 * 13, lab.center().y() - 4, 10, 8)
                        p.fillRect(seg, C_GLOW if i2 < lv else QColor("#22262C"))
                    p.setFont(font_px(13, 700))
                    p.setPen(C_GLOW if lv >= 3 else QColor("#C9A227"))
                    p.drawText(QRect(slot.right() - 78, lab.center().y() - 10, 78, 20),
                               Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                               _STRENGTH_TEXT[lv])

            paint_inset(p, slot, depth=3, radius=3)

            # secret 字段右侧眼形
            if f.get("secret"):
                er = QRect(slot.right() - 36, slot.top() + 11, 30, 30)
                p.setPen(QPen(C_TEXT_DIM, 1.6, Qt.PenStyle.SolidLine,
                              Qt.PenCapStyle.RoundCap))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(er)
                p.drawLine(er.center() - QPoint(5, 5), er.center() + QPoint(5, 5))

            if key == self._bad and self._err:
                p.setPen(QPen(QColor(196, 85, 63, 220), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(slot)

        # OCR 小按钮（有照片才画）
        photos = self._draft.get("photos") or []
        if photos:
            for r, text, k in (
                (self.OCR_BTN, T_UI["ocr_text"], "ocr"),
                (self.OCR_RETRY_BTN, T_UI["ocr_retry"], "ocr_retry"),
            ):
                paint_btn(p, r, text, state=self._btn.state(k),
                          font=font_ui(14, 700), radius=3)

        # 分隔线（跟着按钮走）
        sep = self.CANCEL_BTN.top() - 20
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawLine(PANEL.left() + PAD, sep, PANEL.right() - PAD, sep)

        # 取消 / 保存
        paint_btn(p, self.CANCEL_BTN, T_UI["cancel"],
                  state=self._btn.state("cancel"),
                  font=font_ui(17, 700), radius=3)
        paint_btn(p, self.OK_BTN, T_UI["save"], accent=True,
                  state=self._btn.state("ok"),
                  font=font_ui(17, 800), radius=3)

        p.end()
