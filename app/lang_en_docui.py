"""编辑页 / OCR 确认面板的英文词条（中文原文 → English）。

维护约定（与 app/lang_en.py 一致）：
    键一律写界面上原样的中文（连空格、标点都照抄），改字要同步改这里。
    证件名与字段名不在此登记——它们由 doc_types 直接给英文。
    本模块被 lang_en.py 动态并入 EN / RULES / SUBS。
"""

import re

EN = {
    # ---- 编辑页标题 / 按钮 ----
    "新建条目": "New entry",
    "编辑条目": "Edit entry",
    "类型": "Type",
    "删除": "Delete",
    "确认删除": "Confirm delete",
    "取消": "Cancel",
    "保存": "Save",
    "生成": "Generate",

    # ---- 编辑页副标题 / 提示 ----
    "存进本机加密库，不联网、不上传": "Saved in the local encrypted vault · no network, no upload",
    "改完点保存，本机上立刻生效": "Tap Save when done · takes effect on this device",
    "没有匹配的类型": "No matching type",
    "搜索类型…": "Search type…",

    # ---- 证件分组小标题 ----
    "中国大陆": "Chinese mainland",
    "台湾地区": "Taiwan region",
    "国际": "International",

    # ---- OCR 小按钮 / 确认面板 ----
    "识别照片文字": "Recognize photo text",
    "重新识别": "Re-recognize",
    "识别确认": "OCR review",
    "正在识别…": "Recognizing…",
    "写入表单": "Fill into form",
    "手动填": "Fill manually",
    "猜的": "Guess",
    "没有识别到字段": "No fields recognized",
    "这张图基本没读出文字，换一张更清楚的试试": "Barely any text in this photo — try a sharper one",
    "照片里读到的文字": "Text found in the photo",
    "本机不支持自动识别，可手动填": "OCR unavailable on this device · fill in manually",

    # ---- 照片 / 拦截提示 ----
    "最多 5 张": "Up to 5 photos",
    "请先加一张照片": "Add a photo first",
    "站点 / 名称不能空着": "Name cannot be empty",
    "密钥不对：应填 base32（如 JBSWY3DPEHPK3PXP）": "Invalid secret: use base32 (e.g. JBSWY3DPEHPK3PXP)",
    "卡号要写成 12~19 位数字": "Card number: 12–19 digits",
    "有效期写成 MM/YY，例：09/28": "Valid thru: MM/YY, e.g. 09/28",
    "安全码是卡背 3~4 位数字": "CVV: 3–4 digits on the back",
    "到期日要写成 2027-01-01 这样（或留空）": "Expiry: YYYY-MM-DD like 2027-01-01 (or leave empty)",
}

RULES = [
    (re.compile(r"识别到 (\d+) 行"), r"Recognized \1 line(s)"),
]

SUBS = []
