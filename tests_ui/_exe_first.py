# -*- coding: utf-8 -*-
"""真机验证：双击 exe（无参数、干净目录）会不会自动弹建库面板。"""
import subprocess
import sys
import time

from PIL import ImageGrab

EXE = r"D:\PwmVault\repo\dist\PwmVault\PwmVault.exe"
OUT = r"D:\PwmVault\repo\shots\v173_exe_first_real.png"
BOX = (-900, -60, 0, 1380)          # 竖屏 DISPLAY2

p = subprocess.Popen([EXE, "--pos", "-830,0", "--top"],
                     env={"LOCALAPPDATA": r"D:\Cache\pwm-exe-home",
                          "SystemRoot": r"C:\Windows",
                          "PATH": r"C:\Windows\System32"})
time.sleep(4.0)
ImageGrab.grab(bbox=BOX, all_screens=True).save(OUT)
print("shot", OUT)
time.sleep(0.5)
p.terminate()
try:
    p.wait(timeout=8)
except Exception:
    p.kill()
print("closed")
