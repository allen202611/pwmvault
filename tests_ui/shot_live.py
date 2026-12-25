import ctypes, time, os, subprocess, sys
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

pyw = r"C:\Users\13069\AppData\Local\Programs\Python\Python312\pythonw.exe"
app = r"D:\PwmVault\repo\app\main.py"
shot = sys.argv[1] if len(sys.argv) > 1 else r"D:\PwmVault\repo\shots\v90_create_live.png"
wait = float(sys.argv[2]) if len(sys.argv) > 2 else 1.6

subprocess.Popen([pyw, app, "--pos", "-830,0", "--top"], cwd=r"D:\PwmVault\repo\app")
time.sleep(wait)

# 找窗口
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

r = wintypes.RECT()
user32.GetWindowRect(hwnd, ctypes.byref(r))
print("rect", r.left, r.top, r.right, r.bottom)

# 截竖屏全屏
hdc = user32.GetDC(0)
mdc = gdi32.CreateCompatibleDC(hdc)
W, H = 900, 1440
bmp = gdi32.CreateCompatibleBitmap(hdc, W, H)
gdi32.SelectObject(mdc, bmp)

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

SRCCOPY = 0x00CC0020
gdi32.BitBlt(mdc, 0, 0, W, H, hdc, -900, -60, SRCCOPY)

bi = BITMAPINFOHEADER()
bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
bi.biWidth = W
bi.biHeight = -H
bi.biPlanes = 1
bi.biBitCount = 32
bi.biCompression = 0
buf = ctypes.create_string_buffer(W * H * 4)
gdi32.GetDIBits(mdc, bmp, 0, H, buf, ctypes.byref(bi), 0)

from PIL import Image
im = Image.frombuffer("RGBA", (W, H), buf, "raw", "BGRA", 0, 1).convert("RGB")
os.makedirs(os.path.dirname(shot), exist_ok=True)
im.save(shot)
print("saved", shot)
