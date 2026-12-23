"""条目照片模块的英文词条（中文原文 → English）。

维护约定：
    键一律写界面上原样的中文（连空格、标点都照抄）。
    带数字的句子放 RULES 正则；句内拼串放 SUBS。
    本模块被 lang_en.py 动态并入 EN / RULES / SUBS。
"""

import re

EN = {
    # ---- PhotoStrip ----
    "＋ 加照片": "+ Add photo",
    "还没有照片，点右侧＋添加": "No photos yet · tap + to add",

    # ---- PhotoViewer ----
    "‹ 上一张": "‹ Previous",
    "下一张 ›": "Next ›",
    "删除这张": "Delete this photo",

    # ---- photos.py 返回的中文原因（弹提示用）----
    "最多 5 张照片，先删一张再加": "Up to 5 photos · delete one before adding",
    "这个格式打不开，换一张 JPG/PNG": "Can't open this format · use a JPG/PNG",
    "照片读取失败，文件可能已被移动": "Can't read the photo · the file may have moved",
    "照片添加失败": "Could not add the photo",
}

RULES = [
    (re.compile(r"第 (\d+) / (\d+) 张"), r"\1 of \2"),
]

SUBS = []
