"""条目照片：压缩入库 + 内存缓存 + 条目增删清。

设计取舍：
    - 照片整体塞进条目 dict，随加密库一起保存，天然不落明文目录；本模块不写磁盘。
    - 编码全程走 QBuffer 内存流，不落临时文件。
    - 对外只返回 (payload, 中文原因)，任何异常都吞掉，绝不抛到调用方。
"""
from __future__ import annotations

import base64
import os
from collections import OrderedDict
from datetime import datetime, timezone

from PySide6.QtCore import QBuffer, Qt
from PySide6.QtGui import QImage, QPixmap

MAX_PHOTOS = 5
# 长边 2400：身份证背面「有效期限」那行字只有整幅的 2% 高，
# 压到 1600 时那一行只剩二十来像素，OCR 会把月份整个丢掉。
MAX_EDGE = 2400
QUALITY = 80           # JPEG 质量
MAX_STORE_BYTES = 6 * 1024 * 1024   # 单张原图超过这个就不留原图

_RETRY_QUALITY = 70
_RETRY_LIMIT = 1.5 * 1024 * 1024
_CACHE_MAX = 8

_QIMG_CACHE: OrderedDict[str, QImage] = OrderedDict()
_THUMB_CACHE: OrderedDict[tuple[str, int], QPixmap] = OrderedDict()

_EXTS = ("jpg", "jpeg", "png", "bmp", "gif", "webp", "heic")


# ------------------------------------------------------------------ 编码
def _encode_jpeg(img: QImage, quality: int) -> bytes:
    """QBuffer 内存编码，不碰临时文件。"""
    buf = QBuffer()
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    if not img.save(buf, "jpg", quality):
        raise ValueError("jpeg encode failed")
    return bytes(buf.data())


def encode_file(path: str, keep_original: bool = False) -> tuple[dict | None, str]:
    """读文件 → 等比缩到长边 ≤ MAX_EDGE → 存 JPEG。

    返回 (payload, err)；失败时 payload 为 None，err 是中文原因。
    keep_original=True 且原图 ≤ MAX_STORE_BYTES 时，额外留 orig_b64/orig_fmt/orig_bytes。
    """
    try:
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except Exception:
            return None, "照片读取失败，文件可能已被移动"
        if not raw:
            return None, "这个格式打不开，换一张 JPG/PNG"

        img = QImage()
        if not img.loadFromData(raw):
            return None, "这个格式打不开，换一张 JPG/PNG"

        w, h = img.width(), img.height()
        long_edge = max(w, h)
        if long_edge > MAX_EDGE:
            scale = MAX_EDGE / long_edge
            nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
            img = img.scaled(nw, nh, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)

        data = _encode_jpeg(img, QUALITY)
        # 单张 >1.5MB 再降质量到 70 重试一次；仍超就照存，bytes 如实记录
        if len(data) > _RETRY_LIMIT:
            data70 = _encode_jpeg(img, _RETRY_QUALITY)
            if len(data70) < len(data):
                data = data70

        payload: dict = {
            "w": img.width(),
            "h": img.height(),
            "fmt": "jpg",
            "b64": base64.b64encode(data).decode("ascii"),
            "bytes": len(data),
            "addedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        }

        if keep_original and len(raw) <= MAX_STORE_BYTES:
            ext = os.path.splitext(path)[1].lower().lstrip(".")
            if ext not in _EXTS:
                ext = "bin"
            payload["orig_b64"] = base64.b64encode(raw).decode("ascii")
            payload["orig_fmt"] = ext
            payload["orig_bytes"] = len(raw)

        return payload, ""
    except Exception:
        return None, "这个格式打不开，换一张 JPG/PNG"


# ------------------------------------------------------------------ 解码 / 缓存
def decode(payload: dict) -> bytes:
    """取 base64 → 原始字节；没有就返回 b""。"""
    try:
        b64 = payload.get("b64") if payload else None
        if not b64:
            return b""
        return base64.b64decode(b64)
    except Exception:
        return b""


def _load_qimage(payload: dict) -> QImage | None:
    raw = decode(payload)
    if not raw:
        return None
    img = QImage()
    if not img.loadFromData(raw):
        return None
    return img


def qimage(payload: dict):
    """还原 QImage，带 LRU 缓存（最多 8 张）。失败返回 None。"""
    try:
        key = payload.get("b64") or ""
        if key in _QIMG_CACHE:
            _QIMG_CACHE.move_to_end(key)
            return _QIMG_CACHE[key]
        img = _load_qimage(payload)
        if img is None:
            return None
        _QIMG_CACHE[key] = img
        if len(_QIMG_CACHE) > _CACHE_MAX:
            _QIMG_CACHE.popitem(last=False)
        return img
    except Exception:
        return None


def thumbnail(payload: dict, edge: int = 220):
    """缩略图 QPixmap，带缓存（最多 8 张）。失败返回 None。"""
    try:
        key = (payload.get("b64") or "", edge)
        if key in _THUMB_CACHE:
            _THUMB_CACHE.move_to_end(key)
            return _THUMB_CACHE[key]
        img = qimage(payload)
        if img is None:
            return None
        scaled = img.scaled(edge, edge, Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
        pm = QPixmap.fromImage(scaled)
        _THUMB_CACHE[key] = pm
        if len(_THUMB_CACHE) > _CACHE_MAX:
            _THUMB_CACHE.popitem(last=False)
        return pm
    except Exception:
        return None


# ------------------------------------------------------------------ 条目维护
def _photos(entry: dict) -> list:
    if not isinstance(entry, dict):
        return []
    photos = entry.setdefault("photos", [])
    return photos if isinstance(photos, list) else []


def _stored_bytes(payload: dict) -> int:
    return int(payload.get("bytes", 0)) + int(payload.get("orig_bytes", 0))


def add_photo(entry: dict, path: str, keep_original: bool = False) -> tuple[bool, str]:
    """写进 entry["photos"]，同时维护 entry["photoBytes"] 总字节。"""
    try:
        photos = _photos(entry)
        if len(photos) >= MAX_PHOTOS:
            return False, "最多 5 张照片，先删一张再加"
        payload, err = encode_file(path, keep_original=keep_original)
        if payload is None:
            return False, err
        photos.append(payload)
        entry["photoBytes"] = int(entry.get("photoBytes", 0)) + _stored_bytes(payload)
        return True, ""
    except Exception:
        return False, "照片添加失败"


def remove_photo(entry: dict, index: int) -> bool:
    try:
        photos = _photos(entry)
        if index < 0 or index >= len(photos):
            return False
        payload = photos.pop(index)
        entry["photoBytes"] = max(0, int(entry.get("photoBytes", 0)) - _stored_bytes(payload))
        return True
    except Exception:
        return False


def clear_photos(entry: dict) -> None:
    try:
        entry["photos"] = []
        entry["photoBytes"] = 0
    except Exception:
        pass


def photo_count(entry: dict) -> int:
    try:
        return len(_photos(entry))
    except Exception:
        return 0


def total_bytes(entry: dict) -> int:
    try:
        return int(entry.get("photoBytes", 0))
    except Exception:
        return 0
