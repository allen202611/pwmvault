"""在真窗口里（非离屏）渲染各面板并保存 PNG，用于外观验收。

用法：python tests_ui/grab_panels.py
"""

import os
import sys

sys.path.insert(0, r"D:\PwmVault\repo\app")
sys.path.insert(0, r"D:\PwmVault\repo\PwmVault")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv)

import main as app_main  # noqa: E402
from pwm.vault import Vault  # noqa: E402

path = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev", "demo-data", "vault.pvault")
v = Vault(path)
v.load()
v.unlock("demo123")

win = app_main.AppWindow(v)
win.move(-830, 0)
win.show()
win.show_list(animate=False)
app.processEvents()

out = r"D:\PwmVault\repo\shots"


def grab(name: str) -> None:
    win.grab().save(os.path.join(out, name), "PNG")


def step1() -> None:
    win.open_settings()
    app.processEvents()
    QTimer.singleShot(250, lambda: (grab("g_settings5.png"), step2()))


def step2() -> None:
    win._close_settings()
    win.open_io()
    app.processEvents()
    QTimer.singleShot(250, lambda: (grab("g_io_menu.png"), step3()))


def step3() -> None:
    win._io.stage_import(path)
    app.processEvents()
    QTimer.singleShot(250, lambda: (grab("g_io_import.png"), step4()))


def step4() -> None:
    win._io.confirm_import("demo123")
    app.processEvents()
    QTimer.singleShot(400, lambda: (grab("g_io_done.png"), app.quit()))


QTimer.singleShot(600, step1)
app.exec()
print("grabbed")
