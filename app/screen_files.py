"""文件加密面板（.pvault 容器）：把本地文件加密成单文件容器 / 还原。

观感与 screen_io.py / screen_trash.py 同一套：遮罩 + 面板 + 凹槽行 + 荧光绿主键。

对外（Main 只接这几个信号）：
    panel = FileCryptoPanel()
    panel.closed.connect(fn)            # 返回 / ESC / 点遮罩
    panel.audited.connect(fn)          # fn(中文审计文案)  隐藏原件成功后发
    panel.use_master.connect(fn)       # 点了「用当前库密码」，由主控决定要不要回填
    panel.toast.connect(fn)             # fn(提示文案)  成功 / 失败都走这里
    panel.set_verify(fn)               # fn(password) -> bool，加解密前先验
    panel.set_trash_fn(fn)             # fn(path) -> (ok, msg)，默认 filecrypt.hide_original
    panel.set_dir(path)                # 换候选目录
    panel.refresh()                    # 重新扫目录

红线：
    - 候选目录里的文件不上传、不联网，全部走本地 filecrypt 加解密。
    - 「隐藏原件」必须在同目录已有同名 .pvault 且时间更晚之后才允许，
      否则提示「先加密，再隐藏原件」。
"""

from __future__ import annotations

import os
import subprocess
from datetime import datetime
from typing import Callable, Optional

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

import filecrypt
from ui_theme import (
    C_DANGER,
    C_EDGE_LO,
    C_GLOW,
    C_GLOW_RED,
    C_TEXT,
    C_TEXT_DIM,
    C_TEXT_OFF,
    L_AUX,
    L_BODY,
    L_SECTION,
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

PANEL = QRect(48, 110, 664, 1120)
PAD = 28

LIST_TOP = 116                      # 相对面板顶部
ROW_H = 74
ROW_GAP = 10
VISIBLE = 6                         # 一屏最多 6 行，多的靠滚轮 / 上下键

MSG_REL = LIST_TOP + VISIBLE * ROW_H + (VISIBLE - 1) * ROW_GAP + 18
PWD_LABEL_REL = MSG_REL + 30
PWD_SLOT_REL = PWD_LABEL_REL + 16
PWD_H = 52
MASTER_W = 176

BTN_H = 46
BTN_BOTTOM_OFF = 16

# 右键菜单（自绘小面板，不用 QMenu）
MENU_ITEMS = (
    "加密成 .pvault",
    "解密 .pvault",
    "隐藏原件（进回收站）",
    "在资源管理器打开所在文件夹",
)
MENU_W = 300
MENU_ITEM_H = 46


def _default_dir() -> str:
    """默认候选目录：用户主目录下的「文档」，找不到退回主目录。"""
    home = os.path.expanduser("~")
    for cand in (os.path.join(home, "文档"), os.path.join(home, "Documents")):
        if os.path.isdir(cand):
            return cand
    return home


def _fmt_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / 1024 / 1024:.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size} B"


def _fmt_mtime(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except (ValueError, OSError, OverflowError):
        return "—"


class _PwdEdit(QLineEdit):
    """透明输入框：底色与边框全交给自绘凹槽，它只管文字和光标。"""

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


class FileCryptoPanel(QWidget):
    """文件加密 / 还原面板：列表 + 右键菜单 + 密码槽 + 三个动作键。"""

    closed = Signal()
    audited = Signal(str)
    use_master = Signal()
    toast = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setGeometry(0, 0, W, H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        self._dir = _default_dir()
        self._files: list[dict] = []
        self._scroll = 0
        self._sel = -1
        self._menu_row = -1              # 右键菜单挂在哪一行；-1 表示菜单关着
        self._msg = ""
        self._msg_bad = False
        self._hover: str | None = None
        self._press: str | None = None
        self._btn = BtnLayer()

        self._verify: Optional[Callable[[str], bool]] = None
        self._trash_fn: Callable[[str], tuple[bool, str]] = filecrypt.hide_original

        self._pwd = _PwdEdit(self, "输入密码")
        self._pwd.returnPressed.connect(self._encrypt_selected)

        self._build_geometry()

    # ---------------------------------------------------------------- 几何
    def _visible_rows(self) -> int:
        """列表只有 3 个文件时别再空出 6 行的坑：按实际条数收，最少 3 行。"""
        n = len(getattr(self, "_files", []) or [])
        return max(3, min(VISIBLE, n))

    def _build_geometry(self) -> None:
        pan = self.PANEL
        rows = self._visible_rows()
        msg_rel = (LIST_TOP + rows * ROW_H + (rows - 1) * ROW_GAP + 18)
        pwd_label_rel = msg_rel + 30
        pwd_slot_rel = pwd_label_rel + 16
        self._rel = {"msg": msg_rel, "pwd_label": pwd_label_rel,
                     "pwd_slot": pwd_slot_rel}
        self._geo = {
            "row_x": pan.left() + PAD,
            "row_w": pan.width() - PAD * 2,
            "list_y": pan.top() + LIST_TOP,
            "pwd_slot": QRect(pan.left() + PAD, pan.top() + pwd_slot_rel,
                              pan.width() - PAD * 2 - MASTER_W - 12, PWD_H),
            "master": QRect(pan.right() - PAD - MASTER_W, pan.top() + pwd_slot_rel,
                            MASTER_W, PWD_H),
            "back": QRect(pan.left() + PAD, pan.bottom() - BTN_BOTTOM_OFF, 180, BTN_H),
        }
        self._geo["decrypt"] = QRect(
            self._geo["back"].right() + 16, self._geo["back"].top(), 210, BTN_H)
        self._geo["encrypt"] = QRect(
            self._geo["decrypt"].right() + 16, self._geo["back"].top(),
            pan.right() - PAD - (self._geo["decrypt"].right() + 16), BTN_H)
        self._pwd.setGeometry(self._geo["pwd_slot"].adjusted(1, 1, -1, -1))
        # 登记按钮：能否点沿用现有业务逻辑（未选中时由动作内 toast 兜底）
        self._btn.clear()
        self._btn.add("back", self._geo["back"])
        self._btn.add("decrypt", self._geo["decrypt"])
        self._btn.add("encrypt", self._geo["encrypt"])
        self._btn.add("master", self._geo["master"])

    @property
    def PANEL(self) -> QRect:
        return PANEL

    @property
    def ROW_X(self) -> int:
        return self._geo["row_x"]

    @property
    def ROW_W(self) -> int:
        return self._geo["row_w"]

    @property
    def LIST_Y(self) -> int:
        return self._geo["list_y"]

    # ---------------------------------------------------------------- 接线
    def set_verify(self, fn: Optional[Callable[[str], bool]]) -> None:
        """挂上密码校验：fn(password) -> bool；不通过就提示「密码不对」并不动作。"""
        self._verify = fn

    def set_trash_fn(self, fn: Callable[[str], tuple[bool, str]]) -> None:
        """替换「进回收站」的实现（测试里可换成 stub，别真删文件）。"""
        self._trash_fn = fn

    def set_dir(self, path: str) -> None:
        self._dir = path or _default_dir()
        self.refresh()

    def refresh(self) -> None:
        """重新扫候选目录，复位选中与滚动。"""
        self._files = self._load_files()
        self._scroll = 0
        self._sel = -1
        self._menu_row = -1
        self._build_geometry()      # 条数变了，密码框跟着挪
        self.update()

    # ---------------------------------------------------------------- 数据
    def _load_files(self) -> list[dict]:
        out: list[dict] = []
        try:
            for name in sorted(os.listdir(self._dir)):
                p = os.path.join(self._dir, name)
                if not os.path.isfile(p):
                    continue
                st = os.stat(p)
                out.append({"name": name, "path": p, "size": st.st_size,
                            "mtime": st.st_mtime})
        except OSError:
            out = []
        return out

    def _max_scroll(self) -> int:
        return max(0, len(self._files) - VISIBLE)

    def _row_rect(self, i: int) -> QRect:
        return QRect(self.ROW_X, self.LIST_Y + i * (ROW_H + ROW_GAP),
                     self.ROW_W, ROW_H)

    def _hit_row(self, pos: QPoint) -> int:
        for i in range(min(VISIBLE, len(self._files) - self._scroll)):
            if self._row_rect(i).contains(pos):
                return i
        return -1

    def _selected(self) -> dict | None:
        if self._sel < 0:
            return None
        idx = self._scroll + self._sel
        if 0 <= idx < len(self._files):
            return self._files[idx]
        return None

    # ---------------------------------------------------------------- 菜单几何
    def _menu_rect(self) -> QRect | None:
        if self._menu_row < 0:
            return None
        row = self._menu_row - self._scroll
        if not (0 <= row < min(VISIBLE, len(self._files) - self._scroll)):
            return None
        r = self._row_rect(row)
        x = min(r.right() - MENU_W, PANEL.right() - MENU_W)
        x = max(x, PANEL.left())
        y = r.top()
        return QRect(x, y, MENU_W, len(MENU_ITEMS) * MENU_ITEM_H + 16)

    def _menu_item_rect(self, idx: int) -> QRect:
        m = self._menu_rect() or QRect()
        return QRect(m.left() + 8, m.top() + 8 + idx * MENU_ITEM_H,
                     m.width() - 16, MENU_ITEM_H)

    # ---------------------------------------------------------------- 动作
    def _say(self, text: str, bad: bool = False) -> None:
        self._msg = text
        self._msg_bad = bool(bad)
        self.toast.emit(text)
        self.update()

    def _check_password(self, password: str) -> bool:
        if self._verify is not None:
            try:
                if not self._verify(password):
                    self._say("密码不对", bad=True)
                    return False
            except Exception:
                self._say("密码校验失败", bad=True)
                return False
        return True

    def _encrypt_selected(self) -> None:
        item = self._selected()
        if item is None:
            self._say("请先在列表里选一个文件", bad=True)
            return
        password = self._pwd.text()
        if not self._check_password(password):
            return
        ok, msg, dst = filecrypt.encrypt_file(item["path"], password)
        self._say(msg, bad=not ok)
        if ok:
            self.refresh()

    def _decrypt_selected(self) -> None:
        item = self._selected()
        if item is None:
            self._say("请先在列表里选一个文件", bad=True)
            return
        password = self._pwd.text()
        if not self._check_password(password):
            return
        ok, msg, dst = filecrypt.decrypt_file(item["path"], password)
        self._say(msg, bad=not ok)
        if ok:
            self.refresh()

    def _companion_container(self, path: str) -> str:
        """原件对应的容器名：`a.pdf` → `a.pdf.pvault`。"""
        return path + filecrypt.EXT

    def _hide_selected(self) -> None:
        item = self._selected()
        if item is None:
            self._say("请先在列表里选一个文件", bad=True)
            return
        path = item["path"]
        companion = self._companion_container(path)
        # 必须同目录已有同名 .pvault，且时间晚于原件：先加密，再隐藏
        if not os.path.isfile(companion):
            self._say("先加密，再隐藏原件", bad=True)
            return
        try:
            if os.path.getmtime(companion) <= os.path.getmtime(path):
                self._say("先加密，再隐藏原件", bad=True)
                return
        except OSError:
            self._say("先加密，再隐藏原件", bad=True)
            return

        ok, msg = self._trash_fn(path)
        self._say(msg, bad=not ok)
        if ok:
            self.audited.emit(f"文件已加密并隐藏原件：{os.path.basename(path)}")
            self.refresh()

    def _reveal_folder(self, path: str) -> None:
        folder = os.path.dirname(os.path.abspath(path))
        try:
            subprocess.Popen(["explorer", folder])
        except OSError as exc:
            self._say(f"打不开资源管理器：{exc}", bad=True)

    # ---------------------------------------------------------------- 命中
    def hit(self, pos: QPoint) -> str:
        """返回命中的键名（测试 / 主控都可用）。"""
        if self._menu_rect() is not None:
            for idx in range(len(MENU_ITEMS)):
                if self._menu_item_rect(idx).contains(pos):
                    return f"menu:{idx}"
            m = self._menu_rect()
            if m is not None and m.contains(pos):
                return "menu-bg"
            return "outside"
        if self._geo["back"].contains(pos):
            return "back"
        if self._geo["decrypt"].contains(pos):
            return "decrypt"
        if self._geo["encrypt"].contains(pos):
            return "encrypt"
        if self._geo["master"].contains(pos):
            return "master"
        if self._hit_row(pos) >= 0:
            return "row"
        return "panel" if PANEL.contains(pos) else "outside"

    def _activate(self, hit: str) -> None:
        if hit == "encrypt":
            self._encrypt_selected()
        elif hit == "decrypt":
            self._decrypt_selected()
        elif hit == "back":
            self.closed.emit()
        elif hit == "master":
            self.use_master.emit()
        elif hit.startswith("menu:"):
            idx = int(hit.split(":", 1)[1])
            item = self._selected()
            if item is None:
                return
            if idx == 0:
                self._encrypt_selected()
            elif idx == 1:
                self._decrypt_selected()
            elif idx == 2:
                self._hide_selected()
            elif idx == 3:
                self._reveal_folder(item["path"])
            self._menu_row = -1
        elif hit == "outside":
            self.closed.emit()

    # ---------------------------------------------------------------- 事件
    def mousePressEvent(self, e) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        pos = e.position().toPoint()
        if e.button() == Qt.MouseButton.RightButton:
            row = self._hit_row(pos)
            if row >= 0:
                self._menu_row = self._scroll + row
                self._sel = row
                self.update()
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        # 菜单开着时，先点菜单外的地方：只收菜单，不动其它按键
        if self._menu_row >= 0:
            hit = self.hit(pos)
            if hit.startswith("menu:"):
                self._press = hit
                self.update()
            else:
                self._menu_row = -1
                self.update()
            return
        key = self._btn.press(pos)
        if key is None:
            hit = self.hit(pos)
            if hit == "row":
                self._sel = self._hit_row(pos)
                self.update()
            return
        self._press = key
        self.update()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        hit = self.hit(e.position().toPoint())
        was = self._press
        self._press = None
        self.update()
        if was and hit == was:
            self._activate(was)

    def mouseMoveEvent(self, e) -> None:
        hit = self.hit(e.position().toPoint())
        if hit != self._hover:
            self._hover = hit
            clickable = hit not in (None, "panel", "menu-bg", "outside")
            self.setCursor(Qt.CursorShape.PointingHandCursor if clickable
                           else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, e) -> None:
        self._hover = None
        self.update()

    def wheelEvent(self, e) -> None:
        step = -1 if e.angleDelta().y() > 0 else 1
        self._scroll = max(0, min(self._max_scroll(), self._scroll + step))
        self.update()

    def keyPressEvent(self, e) -> None:
        key = e.key()
        if key == Qt.Key.Key_Escape:
            if self._menu_row >= 0:
                self._menu_row = -1
                self.update()
            else:
                self.closed.emit()
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if key == Qt.Key.Key_Down else -1
            self._scroll = max(0, min(self._max_scroll(), self._scroll + step))
            self.update()

    # ---------------------------------------------------------------- 绘制
    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        p.fillRect(self.rect(), QColor(6, 8, 10, 236))
        paint_vignette(p, self.rect(), strength=120)
        paint_panel(p, PANEL, radius=3, base_hex="#1A1D22")

        self._paint_title(p)
        self._paint_rows(p)
        self._paint_bottom(p)

        menu = self._menu_rect()
        if menu is not None:
            self._paint_menu(p, menu)

        p.end()

    def _paint_title(self, p: QPainter) -> None:
        p.setFont(font_ui(L_SECTION, 700))
        p.setPen(C_TEXT)
        p.drawText(QRect(PANEL.left() + PAD, PANEL.top() + 34,
                         PANEL.width() - PAD * 2, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "文件加密")
        # 副标题分两行排版：安全承诺词必须完整可见，不用省略号吃语义。
        p.setFont(font_ui(L_AUX, 400))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(PANEL.left() + PAD, PANEL.top() + 66,
                         PANEL.width() - PAD * 2, 20),
                   Qt.AlignmentFlag.AlignLeft,
                   "加密成 .pvault 容器，AAD 绑定 pwm-v2-file")
        p.drawText(QRect(PANEL.left() + PAD, PANEL.top() + 90,
                         PANEL.width() - PAD * 2, 20),
                   Qt.AlignmentFlag.AlignLeft,
                   "候选目录里的文件不上传、不联网")

        # 页头下双线：上 #33383F 1px，下 #070909 1px
        p.setPen(QPen(QColor("#33383F"), 1))
        p.drawLine(PANEL.left() + PAD, PANEL.top() + 112,
                   PANEL.right() - PAD, PANEL.top() + 112)
        p.setPen(QPen(QColor("#070909"), 1))
        p.drawLine(PANEL.left() + PAD, PANEL.top() + 113,
                   PANEL.right() - PAD, PANEL.top() + 113)

    def _paint_rows(self, p: QPainter) -> None:
        files = self._files
        if not files:
            self._paint_empty(p)
            return
        for i in range(min(VISIBLE, len(files) - self._scroll)):
            item = files[self._scroll + i]
            r = self._row_rect(i)
            selected = self._sel == i
            paint_inset(p, r, depth=2, radius=3)
            if selected:
                paint_glow_line(p, r.left() + 2, r.top() + 10, r.left() + 2,
                                r.bottom() - 10, C_GLOW, width=2, spread=8)

            f_name = font_ui(16, 700)
            p.setFont(f_name)
            p.setPen(C_TEXT)
            fm = QFontMetrics(f_name)
            name = fm.elidedText(item["name"], Qt.TextElideMode.ElideMiddle,
                                 r.width() - 32)
            p.drawText(QRect(r.left() + 16, r.top() + 10, r.width() - 32, 24),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, name)

            p.setFont(font_ui(12))
            p.setPen(C_TEXT_DIM)
            sub = f"{_fmt_size(item['size'])} · {_fmt_mtime(item['mtime'])}"
            p.drawText(QRect(r.left() + 16, r.top() + 38, r.width() - 32, 20),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, sub)

    def _paint_empty(self, p: QPainter) -> None:
        """空态：图标 + 主文案 20 + 副文案 15，整组在内容区垂直居中，主副间距 8。"""
        region_top = PANEL.top() + LIST_TOP + 4
        region_bottom = PANEL.top() + self._rel["pwd_label"] - 16
        cx = PANEL.center().x()

        icon = 40
        gap1, main_h, gap2, sub_h = 12, 26, 8, 20
        gh = icon + gap1 + main_h + gap2 + sub_h
        top = (region_top + region_bottom) // 2 - gh // 2

        # 容器文件线性图标：折角文件轮廓
        ir = QRect(cx - icon // 2, top, icon, icon)
        p.save()
        p.setPen(QPen(C_TEXT_DIM, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRect(ir.left() + 10, ir.top() + 6, 20, 28))
        p.drawLine(ir.left() + 10, ir.top() + 16, ir.right() - 10, ir.top() + 16)
        p.restore()

        p.setFont(font_ui(20, 600))
        p.setPen(C_TEXT)
        p.drawText(QRect(PANEL.left(), top + icon + gap1, PANEL.width(), main_h),
                   Qt.AlignmentFlag.AlignCenter, "这个目录里没有文件")
        p.setFont(font_ui(15, 400))
        p.setPen(C_TEXT_DIM)
        p.drawText(QRect(PANEL.left(), top + icon + gap1 + main_h + gap2,
                         PANEL.width(), sub_h),
                   Qt.AlignmentFlag.AlignCenter, "把本地文件加密成容器，或还原已有容器")

    def _paint_bottom(self, p: QPainter) -> None:
        # 提示行
        box = QRect(PANEL.left() + PAD, PANEL.top() + self._rel["msg"],
                    PANEL.width() - PAD * 2, 24)
        if self._msg:
            p.setFont(font_ui(13, 700))
            p.setPen(C_GLOW_RED if self._msg_bad else C_GLOW)
            p.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       self._msg)

        # 密码标签 + 槽 + 「用当前库密码」
        p.setFont(font_ui(12, 600))
        p.setPen(C_TEXT)
        p.drawText(PANEL.left() + PAD, PANEL.top() + self._rel["pwd_label"], "密码")
        paint_inset(p, self._geo["pwd_slot"], depth=3, radius=3)

        master = self._geo["master"]
        paint_btn(p, master, "用当前库密码", text_color=C_TEXT,
                  font=font_ui(14, 700), state=self._btn.state("master"))

        # 三个动作键
        self._key(p, self._geo["back"], "back", "返回", quiet=True)
        self._key(p, self._geo["decrypt"], "decrypt", "解密")
        self._key(p, self._geo["encrypt"], "encrypt", "加密", primary=True)

    def _key(self, p: QPainter, rect: QRect, key: str, label: str, *,
             primary: bool = False, quiet: bool = False) -> None:
        accent = primary
        text_col = C_GLOW if primary else (C_TEXT_DIM if quiet else C_TEXT)
        paint_btn(p, rect, label, accent=accent, text_color=text_col,
                  font=font_ui(17, 800 if primary else 700),
                  state=self._btn.state(key))

    def _paint_menu(self, p: QPainter, menu: QRect) -> None:
        paint_panel(p, menu, radius=3, base_hex="#22262C")
        p.setPen(QPen(C_EDGE_LO, 1))
        p.drawRoundedRect(menu.adjusted(0, 0, -1, -1), 3, 3)
        for idx, label in enumerate(MENU_ITEMS):
            r = self._menu_item_rect(idx)
            hovered = self._hover == f"menu:{idx}"
            if hovered:
                p.fillRect(r, QColor(255, 255, 255, 18))
            p.setFont(font_ui(15, 700))
            p.setPen(C_TEXT)
            p.drawText(QRect(r.left() + 14, r.top(), r.width() - 28, r.height()),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
