"""条目照片：压缩入库、缩略图、大图查看、增删与词条。

沿用 tests_ui 现有风格：print ok/FAIL，最后打印「通过 N 项，失败 0 项」，失败 exit 1。
"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile

sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))
os.chdir(os.path.join(_ROOT, "app"))
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-photos-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import photos  # noqa: E402
import photo_widgets  # noqa: E402
import lang_en_photos  # noqa: E402

OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


def make_image(w, h, path, fmt="PNG"):
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(20, 40, 90))
    for y in range(0, h, 7):
        for x in range(0, w, 9):
            img.setPixelColor(x, y, QColor((x * 7) % 255, (y * 13) % 255, 120))
    img.save(path, fmt)
    return path


tmp = tempfile.mkdtemp(prefix="pwm-photos-img-")
big = os.path.join(tmp, "big.png")
make_image(3000, 2000, big)

# ---------------------------------------------------------------- 编码入库
payload, err = photos.encode_file(big)
chk("大图编码成功", payload is not None, err)
# 上限跟着 photos.MAX_EDGE 走：这个值曾为了证件 OCR 精度从 1600 提到 2400，
# 断言写死数字会跟着漂，直接引用常量
chk("长边缩到 MAX_EDGE 以内", payload and max(payload["w"], payload["h"]) <= photos.MAX_EDGE,
    (payload and (payload["w"], payload["h"]), photos.MAX_EDGE))
chk("格式为 jpg", payload and payload["fmt"] == "jpg")
chk("bytes > 0", payload and payload["bytes"] > 0)

# ---------------------------------------------------------------- 增删清
entry = {"photos": [], "photoBytes": 0}
for i in range(5):
    ok, msg = photos.add_photo(entry, big)
    chk("第 %d 张入库" % (i + 1), ok, msg)
ok, msg = photos.add_photo(entry, big)
chk("第 6 张被拒", (not ok) and "最多 5 张" in msg, msg)
chk("数量为 5", photos.photo_count(entry) == 5)

before = photos.total_bytes(entry)
photos.remove_photo(entry, 0)
chk("删除后数量为 4", photos.photo_count(entry) == 4)
chk("总字节随之减少", photos.total_bytes(entry) < before, (before, photos.total_bytes(entry)))
chk("越界删除返回 False", photos.remove_photo(entry, 99) is False)

photos.clear_photos(entry)
chk("清空后数量 0、字节 0",
    photos.photo_count(entry) == 0 and photos.total_bytes(entry) == 0)

# ---------------------------------------------------------------- 原图保留
small = os.path.join(tmp, "small.png")
make_image(200, 150, small)
p_no, _ = photos.encode_file(small, keep_original=False)
chk("keep_original=False 时无 orig_b64", p_no is not None and "orig_b64" not in p_no)
p_yes, _ = photos.encode_file(small, keep_original=True)
chk("keep_original=True 小图有 orig_b64",
    p_yes is not None and "orig_b64" in p_yes and p_yes.get("orig_bytes", 0) > 0,
    p_yes and p_yes.get("orig_bytes"))

# ---------------------------------------------------------------- 解码 / 缓存
raw = photos.decode(payload)
chk("decode 还原字节", len(raw) == payload["bytes"], (len(raw), payload["bytes"]))
chk("decode 缺键返回 b''", photos.decode({}) == b"")
img = photos.qimage(payload)
chk("qimage 还原", img is not None and not img.isNull())
pm = photos.thumbnail(payload, 220)
chk("thumbnail 还原", pm is not None and not pm.isNull())
chk("缩略图长边 ≤ 220", pm and max(pm.width(), pm.height()) <= 220,
    (pm.width(), pm.height()))

# ---------------------------------------------------------------- 坏文件
p_bad, err_bad = photos.encode_file(os.path.join(tmp, "nope.png"))
chk("坏文件返回 None", p_bad is None)
chk("坏文件给中文原因", isinstance(err_bad, str) and err_bad, err_bad)

# ---------------------------------------------------------------- PhotoStrip
strip = photo_widgets.PhotoStrip()
strip.set_photos([payload, payload, payload, payload, payload])
strip.resize(760, 132)

r0 = strip._cell_rect(0)
chk("点缩略图命中 open", strip.hit(r0.center()) == ("open", 0), strip.hit(r0.center()))
cr0 = strip._close_rect(0)
chk("点 ✕ 命中 delete", strip.hit(cr0.center()) == ("delete", 0), strip.hit(cr0.center()))
add = strip._cell_rect(5)
chk("第 6 格命中 add", strip.hit(add.center()) == ("add", -1), strip.hit(add.center()))

got = []
strip.open_requested.connect(lambda i: got.append(("open", i)))
strip.delete_requested.connect(lambda i: got.append(("delete", i)))
strip.add_requested.connect(lambda: got.append(("add", -1)))
QTest.mouseClick(strip, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, r0.center())
QTest.mouseClick(strip, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, cr0.center())
QTest.mouseClick(strip, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, add.center())
chk("open 信号发出", ("open", 0) in got, got)
chk("delete 信号发出", ("delete", 0) in got, got)
chk("add 信号发出", ("add", -1) in got, got)

# ---------------------------------------------------------------- PhotoViewer
viewer = photo_widgets.PhotoViewer()
viewer.show_photo([payload, payload, payload], 1)
chk("show_photo 定位 _index", viewer._index == 1, viewer._index)

QTest.keyClick(viewer, Qt.Key.Key_Right)
chk("右翻到 2", viewer._index == 2, viewer._index)
QTest.keyClick(viewer, Qt.Key.Key_Right)
chk("右翻到底夹住", viewer._index == 2, viewer._index)
QTest.keyClick(viewer, Qt.Key.Key_Left)
QTest.keyClick(viewer, Qt.Key.Key_Left)
QTest.keyClick(viewer, Qt.Key.Key_Left)
chk("左翻到顶夹住", viewer._index == 0, viewer._index)

closed, deleted = [], []
viewer.closed.connect(lambda: closed.append(1))
viewer.deleted.connect(lambda i: deleted.append(i))
QTest.keyClick(viewer, Qt.Key.Key_Escape)
chk("Esc 发 closed", len(closed) == 1, closed)

viewer.show_photo([payload, payload, payload], 2)
dr = viewer._del_rect()
QTest.mouseClick(viewer, Qt.MouseButton.LeftButton,
                 Qt.KeyboardModifier.NoModifier, dr.center())
chk("删除按钮发 deleted", deleted == [2], deleted)

# 空列表不越界
viewer.show_photo([], 0)
chk("空图 _index 为 0", viewer._index == 0)
QTest.keyClick(viewer, Qt.Key.Key_Right)
chk("空图翻页不越界", viewer._index == 0)

# ---------------------------------------------------------------- 词条覆盖
labels = [
    "＋ 加照片", "还没有照片，点右侧＋添加",
    "‹ 上一张", "下一张 ›", "删除这张",
]
missing = [s for s in labels if s not in lang_en_photos.EN]
chk("固定文案都有英文词条", not missing, missing)

counter = "第 1 / 3 张"
rule_ok = any(pat.fullmatch(counter) for pat, _ in lang_en_photos.RULES)
chk("计数句有规则翻译", rule_ok)

print("\n通过 %d 项，失败 %d 项" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
