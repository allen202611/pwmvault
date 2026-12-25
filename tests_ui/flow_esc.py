"""Esc 级联诊断：设置 → 回收站 → Esc×3，逐帧截图。"""
import ctypes, os, subprocess, sys, time
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
pyw = r"C:\Users\13069\AppData\Local\Programs\Python\Python312\pythonw.exe"
APP = r"D:\PwmVault\repo\app\main.py"
OUT = r"D:\PwmVault\repo\shots"
env = dict(os.environ); env["LOCALAPPDATA"] = r"D:\Cache\pwm-shot-home"

subprocess.Popen([pyw, APP, "--pos", "-830,0", "--top", "--unlock", "demo123"],
                 cwd=r"D:\PwmVault\repo\app", env=env)
time.sleep(3.2)

hwnd = 0
def cb(h, l):
    global hwnd
    b = ctypes.create_unicode_buffer(256); user32.GetWindowTextW(h, b, 256)
    if "密码本" in b.value and user32.IsWindowVisible(h):
        r = wintypes.RECT(); user32.GetWindowRect(h, ctypes.byref(r))
        if r.right - r.left > 400: hwnd = h
    return True
user32.EnumWindows(ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)(cb), 0)
r = wintypes.RECT(); user32.GetWindowRect(hwnd, ctypes.byref(r))
CL, CT = r.left + 8, r.top + 31

def focus():
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    cur = ctypes.windll.kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(cur, tid, True); user32.SetForegroundWindow(hwnd)
    user32.AttachThreadInput(cur, tid, False)

def click(x, y, wait=1.0):
    focus(); time.sleep(0.15)
    user32.SetCursorPos(CL + x, CT + y); time.sleep(0.08)
    user32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(wait)

def esc(wait=0.8):
    focus(); time.sleep(0.1)
    user32.keybd_event(0x1B, 0, 0, 0); time.sleep(0.06)
    user32.keybd_event(0x1B, 0, 0x0002, 0); time.sleep(wait)

def shot(name):
    hdc = user32.GetDC(0); mdc = gdi32.CreateCompatibleDC(hdc)
    W, H = 900, 1440
    bmp = gdi32.CreateCompatibleBitmap(hdc, W, H); gdi32.SelectObject(mdc, bmp)
    gdi32.BitBlt(mdc, 0, 0, W, H, hdc, -900, -60, 0x00CC0020)
    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]
    bi = BIH(); bi.biSize = ctypes.sizeof(BIH); bi.biWidth = W; bi.biHeight = -H
    bi.biPlanes = 1; bi.biBitCount = 32
    buf = ctypes.create_string_buffer(W * H * 4); gdi32.GetDIBits(mdc, bmp, 0, H, buf, ctypes.byref(bi), 0)
    from PIL import Image
    Image.frombuffer("RGBA", (W, H), buf, "raw", "BGRA", 0, 1).convert("RGB").save(os.path.join(OUT, name))
    print("saved", name)

click(544, 28)           # 设置
shot("e1_settings.png")
click(568, 1075)         # 回收站
shot("e2_trash.png")
esc(); shot("e3_after1.png")
esc(); shot("e4_after2.png")
esc(); shot("e5_after3.png")
print("done")
