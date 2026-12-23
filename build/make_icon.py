# -*- coding: utf-8 -*-
"""生成 exe 用的图标。

优先用设计稿 build/icon-source.png（1:1 透明底、主体居中），按各尺寸做
Lanczos 缩放后合成多尺寸 .ico；没有设计稿才退回界面同一套绘制
（shell.vault_icon），保证出包流程不会因为缺一张图就断。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))

OUT_DIR = os.path.join(ROOT, "build")
os.makedirs(OUT_DIR, exist_ok=True)
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SOURCE = os.path.join(OUT_DIR, "icon-source.png")

from PIL import Image, ImageDraw  # noqa: E402


def simple_small(size: int) -> Image.Image:
    """32px 以下用简笔版：实景照片缩到 16px 会糊成一团灰点。

    门板 + 银边 + 一圈轮盘 + 中心绿点，四倍超采样再缩，边缘不脏。
    """
    k = 4
    n = size * k
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    m = max(1, n // 16)
    d.rounded_rectangle([m, m, n - m, n - m], radius=n // 6,
                        fill=(35, 38, 43, 255), outline=(170, 178, 186, 255), width=max(2, n // 16))
    dial = [n * 0.24, n * 0.24, n * 0.76, n * 0.76]
    d.ellipse(dial, fill=(58, 64, 72, 255), outline=(140, 150, 160, 255), width=max(2, n // 20))
    core = [n * 0.36, n * 0.36, n * 0.64, n * 0.64]
    d.ellipse(core, fill=(28, 210, 110, 255))
    d.ellipse([n * 0.44, n * 0.44, n * 0.56, n * 0.56], fill=(150, 255, 200, 255))
    return im.resize((size, size), Image.LANCZOS)


pngs = []
if os.path.exists(SOURCE):
    src = Image.open(SOURCE).convert("RGBA")
    # 外圈留 4% 透明边，小尺寸贴边会显脏
    side = max(src.size)
    pad = int(side * 0.04)
    canvas = Image.new("RGBA", (side + 2 * pad, side + 2 * pad), (0, 0, 0, 0))
    canvas.paste(src, ((canvas.width - src.width) // 2, (canvas.height - src.height) // 2), src)
    for size in SIZES:
        p = os.path.join(OUT_DIR, f"icon-{size}.png")
        if size <= 32:
            simple_small(size).save(p)
        else:
            canvas.resize((size, size), Image.LANCZOS).save(p)
        pngs.append(p)
    print("source", os.path.basename(SOURCE), canvas.size)
else:
    from PySide6.QtWidgets import QApplication  # noqa: E402

    app = QApplication.instance() or QApplication([])
    import shell  # noqa: E402

    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = shell.vault_icon(size).pixmap(size, size)
        p = os.path.join(OUT_DIR, f"icon-{size}.png")
        pm.save(p)
        pngs.append(p)

imgs = [Image.open(p).convert("RGBA") for p in pngs]
ico = os.path.join(OUT_DIR, "pwm.ico")
biggest = max(imgs, key=lambda i: i.width)
biggest.save(ico, format="ICO", sizes=[(i.width, i.height) for i in imgs if i.width <= 256])
print("ico", ico, os.path.getsize(ico), "bytes")
for p in pngs:
    print(" ", os.path.basename(p), os.path.getsize(p))
