"""真窗口建库流程：点槽 + 粘贴 + 点「建库并使用」，最后截图。"""
import ctypes, os, subprocess, sys, time
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

pyw = r"C:\Users\13069\AppData\Local\Programs\Python\Python312\pythonw.exe"
app = r"D:\PwmVault\repo\app\main.py"
shot = r"D:\PwmVault\repo\shots\v91_create_done.png"
home = r"D:\Cache\pwm-e2e-home"
os.makedirs(home, exist_ok=True)

env = dict(os.environ)
env["LOCALAPPDATA"] = home
p = subprocess.Popen([pyw, app, "--pos", "-830,0", "--top"], cwd=r"D:\PwmVault\repo\app", env=env)
time.sleep(2.0)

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
assert hwnd, "没找到窗口"

# 激活
tid = user32.GetWindowThreadProcessId(hwnd, None)
cur = ctypes.windll.kernel32.GetCurrentThreadId()
user32.AttachThreadInput(cur, tid, True)
user32.SetForegroundWindow(hwnd)
user32.SetFocus(hwnd)
user32.AttachThreadInput(cur, tid, False)
time.sleep(0.35)

r = wintypes.RECT()
user32.GetWindowRect(hwnd, ctypes.byref(r))
cx0, cy0 = r.left + 8, r.top + 31   # 客户区原点

def click(x, y):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.08)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.15)

def paste(text):
    subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value '" + text + "'"], check=True)
    time.sleep(0.2)
    user32.keybd_event(0x11, 0, 0, 0)
    user32.keybd_event(0x56, 0, 0, 0)
    time.sleep(0.05)
    user32.keybd_event(0x56, 0, 2, 0)
    user32.keybd_event(0x11, 0, 2, 0)
    time.sleep(0.25)

# 槽 1 / 槽 2 / 建库按钮（面板 48,424；槽 76,566 与 76,650；OK 282,824 宽 402 高 56）
click(cx0 + 380, cy0 + 592)
paste("TestVault2026")
click(cx0 + 380, cy0 + 676)
paste("TestVault2026")
time.sleep(0.3)
click(cx0 + 483, cy0 + 852)
time.sleep(1.6)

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
Image.frombuffer("RGBA", (W, H), buf, "raw", "BGRA", 0, 1).convert("RGB").save(shot)
print("saved", shot)

vault = os.path.join(home, "PwmVault", "vault.pvault")
print("vault exists:", os.path.exists(vault), vault)
if os.path.exists(vault):
    print("size", os.path.getsize(vault))
