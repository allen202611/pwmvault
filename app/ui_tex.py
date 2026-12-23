"""AI 材质贴图接入层。

设计原则：**纹理只管颗粒，不管明暗。**
生成图先被压成均值 128 的低对比灰图，再用 SoftLight 叠到底色上——
大于 128 提亮、小于 128 压暗，整体调子仍由 paint_door / paint_disc 的渐变决定。
这样既拿到了实拍的细密结构，又不会破坏规格里定的色板。

纹理缺失时所有函数返回 None，调用方回落到纯程序绘制。
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap, QTransform

TEX_DIR = Path(__file__).resolve().parent.parent / "textures"
if not TEX_DIR.is_dir():                 # 打包后：贴图被塞在临时解包目录里
    import sys

    TEX_DIR = Path(getattr(sys, "_MEIPASS", "")) / "textures"
SIZE = 512           # 单块 tile 边长，2×2 镜像后实际 1024
EDGE_CUT = 0.07      # 生成图边缘常有暗边/白边，先切掉


def _raw(name: str) -> QImage | None:
    path = TEX_DIR / f"{name}.jpg"
    if not path.exists():
        return None
    img = QImage(str(path))
    if img.isNull():
        return None
    mx = int(img.width() * EDGE_CUT)
    my = int(img.height() * EDGE_CUT)
    img = img.copy(mx, my, img.width() - 2 * mx, img.height() - 2 * my)
    side = min(img.width(), img.height())
    return img.copy((img.width() - side) // 2, (img.height() - side) // 2, side, side)


def _flatten(img: QImage, contrast: float) -> QImage:
    """压对比：结果均值固定在 128，只保留 contrast 比例的起伏。"""
    out = QImage(img.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(QColor(128, 128, 128))
    p = QPainter(out)
    p.setOpacity(contrast)
    p.drawImage(0, 0, img)
    p.end()
    return out


def _seamless(img: QImage) -> QImage:
    """四向镜像拼 2×2，平铺时不留接缝。"""
    w, h = img.width(), img.height()
    out = QImage(w * 2, h * 2, QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(out)
    p.drawImage(0, 0, img)
    p.drawImage(w, 0, img.mirrored(True, False))
    p.drawImage(0, h, img.mirrored(False, True))
    p.drawImage(w, h, img.mirrored(True, True))
    p.end()
    return out


@lru_cache(maxsize=16)
def tile(name: str, contrast: float = 0.45, vertical: bool = False) -> QPixmap | None:
    """取一块处理好的可平铺纹理。vertical=True 把横向拉丝转成竖向。"""
    img = _raw(name)
    if img is None:
        return None
    img = img.scaled(
        SIZE, SIZE,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    if vertical:
        img = img.transformed(QTransform().rotate(90))
    img = _flatten(img, contrast)
    return QPixmap.fromImage(_seamless(img))


def available(name: str = "steel") -> bool:
    return _raw(name) is not None


def overlay(p: QPainter, rect, name: str, opacity: float = 0.55,
            contrast: float = 0.45, vertical: bool = False,
            clip: QPainterPath | None = None,
            mode: str = "multiply") -> bool:
    """把纹理压到 rect 上。返回是否真的画了。

    mode="multiply" 只压暗（暗色界面默认，不会雾化）；
    mode="softlight" 明暗双向（会提亮暗部，慎用）。
    """
    pm = tile(name, contrast=contrast, vertical=vertical)
    if pm is None:
        return False
    p.save()
    if clip is not None:
        p.setClipPath(clip)
    if mode == "softlight":
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SoftLight)
    else:
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
    p.setOpacity(opacity)
    p.drawTiledPixmap(rect, pm)
    p.restore()
    return True
