"""真窗口验证 Ctrl+Alt+P：启动 → 真按组合键 → 截图（期望回锁屏）。"""
import ctypes, os, subprocess, sys, time
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
pyw = r"C:\Users\13069\AppData\Local\Programs\Python\Python312\pythonw.exe"
app = r"D:\PwmVault\repo\app\main.py"
out = sys.argv[1] if len(sys.argv) > 1 else r"D:\PwmVault\repo\shots\v100_hotkey_lock.png"
home = r"D:\Cache\pwm-shot-home"

env = dict(os.environ)
env["LOCALAPPDATA"] = home

subprocess.Popen([pyw, app, "--pos", "-830,0", "--top", "--unlock", "demo123"],
                 cwd=r"D:\PwmVault\repo\app", env=env)
time.sleep(3.0)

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
print("hwnd", hwnd)
if not hwnd:
    sys.exit(1)

# 把焦点给窗口，再真按 Ctrl+Alt+P
tid = user32.GetWindowThreadProcessId(hwnd, None)
cur = ctypes.windll.kernel32.GetCurrentThreadId()
user32.AttachThreadInput(cur, tid, True)
user32.SetForegroundWindow(hwnd)
user32.AttachThreadInput(cur, tid, False)
time.sleep(0.4)

KEYUP = 0x0002
for vk in (0x11, 0x12, 0x50):
    user32.keybd_event(vk, 0, 0, 0)
time.sleep(0.35)
for vk in (0x50, 0x12, 0x11):
    user32.keybd_event(vk, 0, KEYUP, 0)
time.sleep(1.2)

hdc = user32.GetDC(0)
mdc = gdi32.CreateCompatibleDC(hdc)
W, H = 900, 1440
bmp = gdi32.CreateCompatibleBitmap(hdc, W, H)
gdi32.SelectObject(mdc, bmp)
gdi32.BitBlt(mdc, 0, 0, W, H, hdc, -900, -60, 0x00CC0020)

class BIH(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]
bi = BIH()
bi.biSize = ctypes.sizeof(BIH); bi.biWidth = W; bi.biHeight = -H; bi.biPlanes = 1; bi.biBitCount = 32
buf = ctypes.create_string_buffer(W * H * 4)
gdi32.GetDIBits(mdc, bmp, 0, H, buf, ctypes.byref(bi), 0)
from PIL import Image
Image.frombuffer("RGBA", (W, H), buf, "raw", "BGRA", 0, 1).convert("RGB").save(out)
print("saved", out)
