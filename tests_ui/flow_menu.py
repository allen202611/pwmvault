"""真窗口走一遍：右键菜单 + 设置里的安全检查 + 点名回列表。

离屏测试证明不了 QMenu 在真 Windows 窗口上的样子，也证明不了"点了真的没崩"。
用法：python tests_ui/flow_menu.py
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
OUT = r"D:\PwmVault\repo\shots"
HOME = r"D:\Cache\pwm-shot-home"

env = dict(os.environ)
env["LOCALAPPDATA"] = HOME

proc = subprocess.Popen([pyw, APP, "--pos", "-830,0", "--top", "--demo"],
                        cwd=r"D:\PwmVault\repo\app", env=env)
time.sleep(3.4)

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
    proc.terminate()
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


def focus(verbose=False):
    fg0 = user32.GetForegroundWindow()
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    cur = ctypes.windll.kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(cur, tid, True)
    user32.BringWindowToTop(hwnd)
    ok = user32.SetForegroundWindow(hwnd)
    # 前台锁兜底：先敲一下 ALT，系统会放行本进程设前台
    if user32.GetForegroundWindow() != hwnd:
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
        user32.SetFocus(hwnd)
    user32.AttachThreadInput(cur, tid, False)
    if verbose:
        print(f"fg: before={fg0} now={user32.GetForegroundWindow()} hwnd={hwnd} "
              f"setret={ok} same={user32.GetForegroundWindow() == hwnd}")
    return user32.GetForegroundWindow() == hwnd


def click(x, y, wait=0.9, right=False):
    focus()
    time.sleep(0.15)
    user32.SetCursorPos(CL + x, CT + y)
    time.sleep(0.08)
    if right:
        user32.mouse_event(0x0008, 0, 0, 0, 0)
        time.sleep(0.05)
        user32.mouse_event(0x0010, 0, 0, 0, 0)
    else:
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.05)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(wait)


def type_text(text, gap=0.06):
    """逐字打进去（全小写字母+数字，不涉及 shift）。"""
    focus()
    time.sleep(0.1)
    for ch in text:
        vk = user32.VkKeyScanW(ord(ch)) & 0xFF
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.02)
        user32.keybd_event(vk, 0, 2, 0)
        time.sleep(gap)


def esc(wait=0.7):
    focus()
    user32.keybd_event(0x1B, 0, 0, 0)
    user32.keybd_event(0x1B, 0, 0x0002, 0)
    time.sleep(wait)


shot("v140_flow_lock.png")

# 真敲主密码：点输入槽 → 打字 → 点解锁
click(380, 454, wait=0.6)
focus(verbose=True)
type_text("demo123")
time.sleep(0.3)
click(380, 838, wait=1.6)
shot("v140_flow_list.png")
click(380, 700, wait=0.3)             # 点列表中部空白激活窗口（别点右上角，那是锁定键）
click(380, 700, wait=0.35)            # 第一下只激活，第二下才真点到控件
click(150, 250, right=True, wait=1.1)  # 右键列表里的条目行
shot("v141_flow_menu.png")
esc(0.8)                              # 关菜单
shot("v142_flow_menu_closed.png")

# 设置 → 安全检查（第 9 行）
click(544, 28, wait=1.0)
shot("v143_flow_settings.png")
click(596, 1015, wait=1.2)            # 「安全检查 · 看看」
shot("v144_flow_audit.png")
esc(0.8)                              # 关安全检查 → 回设置
esc(0.8)                              # 关设置 → 回列表
shot("v145_flow_back.png")

time.sleep(0.3)
proc.terminate()
print("done")
