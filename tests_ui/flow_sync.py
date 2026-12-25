# -*- coding: utf-8 -*-
"""真窗口走一遍 S3：exe → 解锁 → 设置 → 局域网同步 → 开接收 → 回列表。

验的是打包版里 screen_sync / lan_sync 真的能用，而不只是能 import。
用法：python tests_ui/flow_sync.py
"""

import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
EXE = r"D:\PwmVault\repo\dist\PwmVault\PwmVault.exe"
OUT = r"D:\PwmVault\repo\shots"
HOME = r"D:\Cache\pwm-shot-home"

env = dict(os.environ)
env["LOCALAPPDATA"] = HOME

proc = subprocess.Popen([EXE, "--pos", "-830,0", "--top", "--demo"],
                        cwd=os.path.dirname(EXE), env=env)
time.sleep(7.5)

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


def focus():
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    cur = ctypes.windll.kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(cur, tid, True)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    if user32.GetForegroundWindow() != hwnd:
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.SetForegroundWindow(hwnd)
        user32.SetFocus(hwnd)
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


def type_text(text, gap=0.06):
    focus()
    time.sleep(0.1)
    for ch in text:
        vk = user32.VkKeyScanW(ord(ch)) & 0xFF
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.02)
        user32.keybd_event(vk, 0, 2, 0)
        time.sleep(gap)


def esc(wait=0.8):
    focus()
    user32.keybd_event(0x1B, 0, 0, 0)
    user32.keybd_event(0x1B, 0, 0x0002, 0)
    time.sleep(wait)


def click_dialog_button(word):
    """Windows 防火墙那种系统弹窗：找到按钮点掉。"""
    hit = []

    def scan(h, l):
        cls = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(h, cls, 64)
        txt = ctypes.create_unicode_buffer(128)
        user32.GetWindowTextW(h, txt, 128)
        if cls.value == "#32770" and ("安全中心" in txt.value or "防火墙" in txt.value):
            def inner(c, l2):
                cb2 = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(c, cb2, 64)
                t2 = ctypes.create_unicode_buffer(128)
                user32.GetWindowTextW(c, t2, 128)
                if cb2.value == "Button" and word in t2.value:
                    hit.append((t2.value, c))
                return True

            user32.EnumChildWindows(h, CB(inner), 0)
        return True

    user32.EnumWindows(CB(scan), 0)
    if not hit:
        print("  (没有弹窗)")
        return False
    label, h = hit[0]
    rr = wintypes.RECT()
    user32.GetWindowRect(h, ctypes.byref(rr))
    cx, cy = (rr.left + rr.right) // 2, (rr.top + rr.bottom) // 2
    print(f"  点弹窗按钮 {label!r} @ {cx},{cy}")
    user32.SetCursorPos(cx, cy)
    time.sleep(0.2)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.06)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(1.0)
    return True


try:
    click(380, 454, wait=0.6)          # 点密码槽
    type_text("demo123")
    click(380, 838, wait=1.8)          # 解锁键
    click(380, 700, wait=0.3)          # 激活窗口
    click(380, 700, wait=0.4)
    shot("v190_flow_list.png")

    click(544, 28, wait=1.2)           # 顶栏「设置」
    shot("v191_flow_settings.png")

    click(594, 1082, wait=1.4)         # 第 9 行「局域网同步 · 打开」
    shot("v192_flow_sync_panel.png")

    click(596, 427, wait=2.2)          # 「打开」接收
    click_dialog_button("允许")
    time.sleep(1.0)
    shot("v193_flow_sync_on.png")

    click(596, 495, wait=1.2)          # 「自动同步 · 打开」
    shot("v196_flow_sync_auto.png")

    click(596, 495, wait=1.0)          # 再关掉，别留着自动推

    click(596, 444, wait=1.4)          # 再点一次关掉（同一个键，文案变了）
    shot("v194_flow_sync_off.png")

    esc(1.2)                           # 关面板回设置
    shot("v195_flow_back_settings.png")
finally:
    time.sleep(0.5)
    proc.terminate()
    print("done")
