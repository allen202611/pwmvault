"""生成商店截图：用真 AppWindow 离屏渲染，再摆到 900x1440 画布上。

为什么这么做：
    商店对桌面截图的最低要求是 768x1366（竖版）。产品窗口是 760x1340，
    真机截图 `shots\\` 里那些是「连桌面一起截」的，背后带着别的窗口，不能上架；
    所以这里用同一套 Qt 代码离屏渲染，再把 760x1340 原尺寸居中放到 900x1440
    深色画布上——不放大、不重绘、不伪造界面，只是补背景。

跑法（仓库根目录）：
    python build\\make_store_shots.py
产物：
    release\\<版本>\\store\\screenshots\\01_锁定屏.png … 04_设置.png
    release\\<版本>\\store\\screenshots\\说明.txt
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_DIR = os.path.join(ROOT, "app")
VERSION_PY = os.path.join(ROOT, "app", "version.py")

CANVAS = (900, 1440)
BG_TOP = (22, 24, 29)
BG_BOTTOM = (12, 13, 16)


def read_version() -> str:
    ns: dict = {}
    with open(VERSION_PY, "r", encoding="utf-8") as fh:
        exec(compile(fh.read(), VERSION_PY, "exec"), ns)
    return str(ns["VERSION"])


def render_app_shots(srcdir: str) -> list[tuple[str, str]]:
    """离屏跑真窗口，抓 4 张干净的界面图。返回 [(文件名, 说明)]。"""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-store-")
    os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]
    os.environ["PWMVAULT_DEV_DIR"] = os.path.join(os.environ["LOCALAPPDATA"], "PwmVault-Dev")
    os.environ["PWM_BRIDGE_PORT"] = "47901"

    sys.path.insert(0, APP_DIR)
    sys.path.insert(0, ROOT)
    sys.path.insert(0, os.path.join(ROOT, "PwmVault"))
    cwd = os.getcwd()
    os.chdir(APP_DIR)

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])

    import demo_lib
    from main import AppWindow
    from screen_io import load_system_fonts

    load_system_fonts()          # 不然中文全是方框
    vault = demo_lib.ensure()

    made: list[tuple[str, str]] = []

    def grab(win, name: str, caption: str) -> None:
        win.show()
        app.processEvents()
        pix = win.grab()
        path = os.path.join(srcdir, name)
        pix.save(path, "PNG")
        print(f"  {name}  {pix.width()}x{pix.height()}")
        made.append((name, caption))

    # 1 锁屏 + 2 列表：同一个窗口，先抓锁屏再解锁
    w1 = AppWindow(vault)
    grab(w1, "01_锁定屏.png", "主密码锁定，库和密钥只在本机")
    w1._try_unlock(demo_lib.DEMO_MASTER)
    app.processEvents()
    w1.show_list(animate=False)
    app.processEvents()
    grab(w1, "02_列表屏.png", "按站点分组，点一下就复制密码")

    # 3 设置
    w2 = AppWindow(vault)
    w2._try_unlock(demo_lib.DEMO_MASTER)
    w2.show_list(animate=False)
    w2.open_settings()
    app.processEvents()
    grab(w2, "03_设置.png", "备份、回收站、局域网同步、审计都在这里")

    # 4 密码体检
    w3 = AppWindow(vault)
    w3._try_unlock(demo_lib.DEMO_MASTER)
    w3.show_list(animate=False)
    w3.open_audit()
    app.processEvents()
    grab(w3, "04_密码体检.png", "重复、弱密码、过期一次列清")

    os.chdir(cwd)
    return made


def compose(src: str, out: str) -> tuple[int, int]:
    """760x1340 居中放到 900x1440 深色画布，加一点投影，不放大。"""
    from PIL import Image, ImageDraw, ImageFilter

    with Image.open(src) as im:
        im = im.convert("RGB")
        w, h = im.size

    W, H = CANVAS
    bg = Image.new("RGB", (W, H), BG_TOP)
    d = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / (H - 1)
        d.line([(0, y), (W, y)], fill=tuple(
            int(BG_TOP[i] * (1 - t) + BG_BOTTOM[i] * t) for i in range(3)))

    x = (W - w) // 2
    y = (H - h) // 2

    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(shadow)
    ds.rectangle([x - 8, y - 4, x + w + 8, y + h + 14], fill=(0, 0, 0, 170))
    shadow = shadow.filter(ImageFilter.GaussianBlur(14))
    bg = Image.alpha_composite(bg.convert("RGBA"), shadow).convert("RGB")

    bg.paste(im, (x, y))
    border = ImageDraw.Draw(bg)
    border.rectangle([x - 1, y - 1, x + w, y + h], outline=(44, 48, 56))
    bg.save(out, "PNG", optimize=True)
    return W, H


def main() -> int:
    version = read_version()
    outdir = os.path.join(ROOT, "release", version, "store", "screenshots")
    srcdir = os.path.join(ROOT, "dist", "store-src")
    for p in (outdir, srcdir):
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
        os.makedirs(p)

    print("离屏渲染界面…")
    picks = render_app_shots(srcdir)

    print("摆到 900x1440 画布…")
    for name, _cap in picks:
        s = os.path.join(srcdir, name)
        if os.path.exists(s):
            compose(s, os.path.join(outdir, name))
            print(f"  {name}  900x1440")

    lines = ["# 商店截图与说明文字（按顺序上传）", ""]
    for name, cap in picks:
        lines.append(f"- `{name}`：{cap}")
    lines += ["", "截图由 build\\make_store_shots.py 用真窗口离屏渲染，未经过美化/合成假界面。"]
    with open(os.path.join(outdir, "说明.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"\n→ {outdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
