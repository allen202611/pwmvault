"""真窗口走一遍各面板：列表 → 设置 → 新建 → 回收站，逐张截图。

用法：python tests_ui/flow_panels.py [输出目录]
"""

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
pyw = r"C:\Users\13069\AppData\Local\Programs\Python\Python312\pythonw.exe"
APP = r"D:\PwmVault\repo\app\main.py"
OUT = sys.argv[1] if len(sys.argv) > 1 else r"D:\PwmVault\repo\shots"
HOME = r"D:\Cache\pwm-shot-home"

env = dict(os.environ)
env["LOCALAPPDATA"] = HOME

subprocess.Popen([pyw, APP, "--pos", "-830,0", "--top", "--unlock", "demo123"],
                 cwd=r"D:\PwmVault\repo\app", env=env)
time.sleep(3.2)

hwnd = 0


def cb(h, l):
    global hwnd
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(h, buf, 256)
    if "密码本" in buf.value and user32.IsWindowVisible(h):
        r = wintypes.RECT()
        user32.GetWindowRect(h, ctypes.byref(r))
        if r.right - r.left > 400:
            hwnd = h
    return True


CB = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows(CB(cb), 0)
if not hwnd:
    print("no window")
    sys.exit(1)

r = wintypes.RECT()
user32.GetWindowRect(hwnd, ctypes.byref(r))
print("rect", r.left, r.top, r.right - r.left, r.bottom - r.top)
CL, CT = r.left + 8, r.top + 31


def shot(name):
    hdc = user32.GetDC(0)
    mdc = gdi32.CreateCompatibleDC(hdc)
    W, H = 900, 1440
    bmp = gdi32.CreateCompatibleBitmap(hdc, W, H)
    gdi32.SelectObject(mdc, bmp)
    gdi32.BitBlt(mdc, 0, 0, W, H, hdc, -900, -60, 0x00CC0020)

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    bi = BIH()
    bi.biSize = ctypes.sizeof(BIH)
    bi.biWidth, bi.biHeight = W, -H
    bi.biPlanes, bi.biBitCount = 1, 32
    buf = ctypes.create_string_buffer(W * H * 4)
    gdi32.GetDIBits(mdc, bmp, 0, H, buf, ctypes.byref(bi), 0)
    from PIL import Image

    path = os.path.join(OUT, name)
    Image.frombuffer("RGBA", (W, H), buf, "raw", "BGRA", 0, 1).convert("RGB").save(path)
    print("saved", path)


def focus():
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    cur = ctypes.windll.kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(cur, tid, True)
    user32.SetForegroundWindow(hwnd)
    user32.AttachThreadInput(cur, tid, False)


def click(x, y, wait=0.9):
    focus()
    time.sleep(0.15)
    user32.SetCursorPos(CL + x, CT + y)
    time.sleep(0.08)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(wait)


def esc(wait=0.6):
    focus()
    user32.keybd_event(0x1B, 0, 0, 0)
    user32.keybd_event(0x1B, 0, 0x0002, 0)
    time.sleep(wait)


shot("v110_flow_list.png")
click(544, 28)                       # 设置
shot("v111_flow_settings.png")
click(508 + 60, 1038 + 14 + 23, wait=1.2)  # 设置里第 8 行「回收站·打开」
shot("v112_flow_trash.png")
esc(1.0)                             # 关回收站 → 回设置
esc(1.0)                             # 关设置 → 回列表
click(680, 12, wait=0.35)            # 先点标题栏空白，确保这次是真把窗口点到前台
click(60, 28)                        # 新建
shot("v113_flow_new.png")
esc()

print("done")
