"""通用真窗口截图：python run_shot.py <out.png> <home|-> [额外参数...]"""
import ctypes, os, subprocess, sys, time
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
pyw = r"C:\Users\13069\AppData\Local\Programs\Python\Python312\pythonw.exe"
app = r"D:\PwmVault\repo\app\main.py"

out = sys.argv[1]
home = sys.argv[2] if len(sys.argv) > 2 else "-"
extra = sys.argv[3:]

env = dict(os.environ)
if home != "-":
    os.makedirs(home, exist_ok=True)
    env["LOCALAPPDATA"] = home

subprocess.Popen([pyw, app, "--pos", "-830,0", "--top"] + extra,
                 cwd=r"D:\PwmVault\repo\app", env=env)
time.sleep(2.6)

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
os.makedirs(os.path.dirname(out), exist_ok=True)
Image.frombuffer("RGBA", (W, H), buf, "raw", "BGRA", 0, 1).convert("RGB").save(out)
print("saved", out)
