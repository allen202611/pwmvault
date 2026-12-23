"""OCR 模块自带的英文文案表（中文原文 → English）。

维护约定（与 app/lang_en.py 一致）：
    键一律写界面上原样的中文（连空格、标点都照抄），改字要同步改这里。
    本模块只在离线 OCR 不可用 / 识别失败等提示语上用到这些句子。
    RULES / SUBS 留空占位：需要带数字的拼接句时再按 lang_en.py 的格式补。
"""

import re  # noqa: F401  (RULES/SUBS 将来要用正则)

EN = {
    # ---------------- OCR 不可用 / 失败提示 ----------------
    "本机不支持自动识别，可手动填": "OCR unavailable on this device · fill in manually",
    "图片数据为空": "Empty image",
    "识别失败": "Recognition failed",
    "未识别到文字": "No text recognized",
    "四个方向都没读出文字，换张更清楚的": "No text in any orientation — try a clearer photo",
}

# 整句正则规则（先具体后笼统），暂未使用
RULES: list = []

# 句内片段替换规则，暂未使用
SUBS: list = []
