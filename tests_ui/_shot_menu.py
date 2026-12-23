"""抓右键菜单的样子（离屏 render 菜单，不真的弹出）。"""
import os
import sys
import tempfile

sys.path.insert(0, r"D:\PwmVault\repo\app")
sys.path.insert(0, r"D:\PwmVault\repo")
sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")
os.chdir(r"D:\PwmVault\repo\app")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-shot-menu-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

app = QApplication([])

import screen_io as SIO  # noqa: E402
import screen_list as SL  # noqa: E402
from ui_theme import font_ui  # noqa: E402

SIO.load_system_fonts()
OUT = r"D:\PwmVault\repo\shots"


def render(rows, title, name, hover=None):
    m = QMenu()
    m.setStyleSheet(SL._MENU_QSS)
    m.setFont(font_ui(14))
    head = m.addAction(title)
    head.setEnabled(False)
    m.addSeparator()
    acts = []
    for row in rows:
        if row is None:
            m.addSeparator()
            continue
        label, sc, code = row
        a = m.addAction(label)
        if sc:
            a.setShortcut(QKeySequence(sc))
            a.setShortcutVisibleInContextMenu(True)
        acts.append(a)
    m.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    m.show()
    app.processEvents()
    m.adjustSize()
    app.processEvents()
    if hover is not None:
        acts[hover].setIcon  # 触碰一下对象
    w, h = m.width(), m.height()
    canvas = QPixmap(w, h)
    canvas.fill(QColor("#14161A"))
    p = QPainter(canvas)
    m.render(p, QPoint(0, 0))
    p.end()
    path = os.path.join(OUT, name)
    print(("ok  " if canvas.save(path, "PNG") else "FAIL") + f" {w}x{h} {path}")
    m.close()


render([("复制密码", "Ctrl+C", "copy"),
        ("复制账号", "Ctrl+Shift+C", "copy_user"),
        ("复制验证码", "", "copy_totp"),
        None,
        ("编辑这条", "F2", "edit"),
        ("取消收藏", "Ctrl+D", "fav"),
        None,
        ("删除（可恢复）", "Delete", "delete")],
       "GitHub · 默认", "v133_menu_item.png")

render([("新建条目", "Ctrl+N", "new"),
        ("设置", "", "settings"),
        ("导入导出", "Ctrl+I", "io"),
        ("立刻备份", "Ctrl+B", "backup"),
        None,
        ("锁定", "Esc", "lock")],
       "密码本 · 全局操作", "v134_menu_blank.png")
print("done")

