"""S0 骨架：单实例 + 系统托盘 + 全局热键占位。

S0 只搭骨架不接业务：
    - 单实例：第二个进程把第一个叫到前面，自己退出（避免两个窗口抢同一个库）。
    - 托盘：显示 / 锁定 / 退出。图标自绘，不用外部资源文件。
    - 全局热键：留函数位，S1 再接 RegisterHotKey。
"""
from __future__ import annotations

import os
import sys
from typing import Optional

from PySide6.QtCore import QObject, QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget

INSTANCE_KEY = "PwmVault.S0.SingleInstance"


# --------------------------------------------------------------------------
# 单实例
# --------------------------------------------------------------------------
class SingleInstance(QObject):
    """第一个进程 listen 成功；后来的进程发一条 "show" 就退出。"""

    activated = Signal()   # 另一个进程要求把窗口叫到前面

    def __init__(self, key: str = INSTANCE_KEY, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._key = key
        self._server: Optional[QLocalServer] = None

    def try_become_primary(self) -> bool:
        probe = QLocalSocket()
        probe.connectToServer(self._key)
        if probe.waitForConnected(200):
            probe.write(b"show")
            probe.flush()
            probe.waitForBytesWritten(200)
            probe.disconnectFromServer()
            return False

        QLocalServer.removeServer(self._key)   # 清掉崩溃残留
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_new_connection)
        return self._server.listen(self._key)

    def _on_new_connection(self) -> None:
        while self._server and self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            conn.readyRead.connect(lambda c=conn: self._read(c))
            conn.disconnected.connect(conn.deleteLater)

    def _read(self, conn) -> None:
        data = bytes(conn.readAll())
        if b"show" in data:
            self.activated.emit()
        conn.disconnectFromServer()


# --------------------------------------------------------------------------
# 托盘图标（自绘，与门板同一套色）
# --------------------------------------------------------------------------
def _icon_source() -> str:
    """设计稿图标：打包内置一份，开发时直接读 build 目录。"""
    cands = []
    base = getattr(sys, "_MEIPASS", "")
    if base:
        cands.append(os.path.join(base, "icon-256.png"))
    here = os.path.dirname(os.path.abspath(__file__))
    cands += [os.path.join(here, "..", "build", "icon-256.png"),
              os.path.join(here, "..", "build", "icon-source.png")]
    for c in cands:
        if os.path.exists(c):
            return c
    return ""


def vault_icon(size: int = 32) -> QIcon:
    src = _icon_source()
    if src:
        icon = QIcon()
        pm = QPixmap(src)
        if not pm.isNull():
            for s in (16, 20, 24, 32, 40, 48, 64, 128, 256):
                icon.addPixmap(pm.scaled(s, s, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
            return icon
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    r = QRectF(2, 2, size - 4, size - 4)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#1E2126"))
    p.drawRoundedRect(r, 4, 4)

    p.setPen(QPen(QColor("#3A4048"), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(r, 4, 4)

    # 锁：锁体 + 锁梁
    body = QRectF(size * 0.29, size * 0.455, size * 0.42, size * 0.325)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#4FB477"))
    p.drawRoundedRect(body, max(2.0, size * 0.02), max(2.0, size * 0.02))

    # 锁体顶上一条淡高光，别像一块死绿
    p.setBrush(QColor(255, 255, 255, 38))
    p.drawRoundedRect(QRectF(body.left() + 1, body.top() + 1,
                             body.width() - 2, max(1.0, body.height() * 0.14)), 1, 1)

    # 钥匙孔：32px 以下会糊成一团，小尺寸不画
    if size >= 40:
        p.setBrush(QColor("#14161A"))
        p.drawEllipse(QRectF(size * 0.452, size * 0.545, size * 0.096, size * 0.096))
        p.drawRoundedRect(QRectF(size * 0.487, size * 0.605,
                                 size * 0.026, size * 0.085), 1, 1)

    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#4FB477"), max(1.6, size * 0.075)))
    arc = QRectF(size * 0.345, size * 0.235, size * 0.31, size * 0.31)
    p.drawArc(arc, 0 * 16, 180 * 16)

    p.end()
    return QIcon(pm)


# --------------------------------------------------------------------------
# 托盘
# --------------------------------------------------------------------------
class Tray(QObject):
    """托盘菜单：显示 / 锁定 / 退出。"""

    show_requested = Signal()
    lock_requested = Signal()
    quit_requested = Signal()
    sync_requested = Signal()      # 立刻跟上次那台对一次
    host_unlock_requested = Signal(bool)   # 无人值守解锁：给巧手用

    def __init__(self, parent_widget: QWidget, host_unlock_on: bool = False):
        super().__init__(parent_widget)
        self._win = parent_widget
        self._icon = QSystemTrayIcon(vault_icon(32), self)
        self._icon.setToolTip("密码保险柜 · 本地加密，不联网")

        menu = QMenu()
        menu.setStyleSheet(
            "QMenu{background:#1E2126;color:#E6E8EB;border:1px solid #3A4048;padding:4px;}"
            "QMenu::item{padding:7px 26px 7px 16px;}"
            "QMenu::item:selected{background:#2A2F36;}"
            "QMenu::separator{height:1px;background:#3A4048;margin:4px 8px;}"
        )
        act_show = menu.addAction("显示密码保险柜")
        act_show.triggered.connect(self.show_requested.emit)
        act_sync = menu.addAction("同步一次")
        act_sync.triggered.connect(self.sync_requested.emit)
        menu.addSeparator()
        act_host = menu.addAction("无人值守解锁（给巧手）")
        act_host.setCheckable(True)
        act_host.setChecked(bool(host_unlock_on))
        act_host.toggled.connect(self.host_unlock_requested.emit)
        self._act_host = act_host
        menu.addSeparator()
        act_lock = menu.addAction("锁定")
        act_lock.triggered.connect(self.lock_requested.emit)
        menu.addSeparator()
        act_quit = menu.addAction("退出")
        act_quit.triggered.connect(self.quit_requested.emit)

        self._icon.setContextMenu(menu)
        self._icon.activated.connect(self._on_activated)

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_requested.emit()

    def sync_host_unlock(self, on: bool) -> None:
        """外部改了状态（CLI/设置页）时同步菜单勾选，别让菜单说谎。"""
        act = getattr(self, "_act_host", None)
        if act is None:
            return
        act.blockSignals(True)
        act.setChecked(bool(on))
        act.blockSignals(False)

    def show(self) -> None:
        self._icon.show()

    def notify(self, title: str, body: str) -> None:
        self._icon.showMessage(title, body, vault_icon(32), 3000)


# --------------------------------------------------------------------------
# 全局热键：Ctrl+Alt+P 回锁屏
#
# 不用 RegisterHotKey —— 那个会独占系统组合键，注册失败就没救；
# 改成每 120ms 探一次三个键的按键状态，代价可忽略，也不跟别的软件抢。
# --------------------------------------------------------------------------
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_SHIFT = 0x10
VK_P = 0x50
VK_V = 0x56


def hotkey_down() -> bool:
    """Ctrl + Alt + P 此刻是否都按着。"""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        return all(user32.GetAsyncKeyState(v) & 0x8000
                   for v in (VK_CONTROL, VK_MENU, VK_P))
    except Exception:
        return False


def fill_hotkey_down() -> bool:
    """Ctrl + Shift + V：把选中条目一键打进当前前台窗口。"""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        keys = (VK_CONTROL, VK_SHIFT, VK_V)
        return all(user32.GetAsyncKeyState(v) & 0x8000 for v in keys)
    except Exception:
        return False


# --------------------------------------------------------------------------
# 全局热键（RegisterHotKey 版，留作参考/备用）
# --------------------------------------------------------------------------
def register_hotkey(hwnd: int, mods: int = 0x0002 | 0x0001, vk: int = 0x50) -> bool:
    """Ctrl+Alt+P -> 锁定。S0 不接线，S1 在 nativeEvent 里收 WM_HOTKEY。

    mods: MOD_ALT 0x0001 | MOD_CONTROL 0x0002 | MOD_SHIFT 0x0004 | MOD_WIN 0x0008
    vk:   'P' = 0x50
    """
    try:
        import ctypes

        return bool(ctypes.windll.user32.RegisterHotKey(int(hwnd), 1, mods, vk))
    except Exception:
        return False

def caps_locked() -> bool:
    """大写锁定开着没有。输主密码时最容易吃这个亏，锁屏上得提醒一句。"""
    try:
        import ctypes

        return bool(ctypes.windll.user32.GetKeyState(0x14) & 1)
    except Exception:
        return False
