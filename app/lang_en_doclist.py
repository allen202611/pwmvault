"""列表屏 / 详情卡证件类新增文案的英文词条（中文原文 → English）。

维护约定（与 app/lang_en_photos.py 一致）：
    键一律写界面上原样的中文（连空格、标点都照抄）；带数字的句子放 RULES
    正则；句内拼串放 SUBS。证件名与字段名由 doc_types 直接给中英双值，
    这里不收。与主词典 / lang_en_docui 重合的词，译文保持一致，不另起译法。
"""

import re

EN = {
    # ---- 详情卡动作入口（与 docui / 主词典同译法） ----
    "重新识别": "Re-recognize",
    "编辑": "Edit",
    "复制": "Copy",
    # ---- 行 / 详情卡兜底小标签（证件名本身不走这里） ----
    "持有人": "Holder",
    "证件": "Document",
}

RULES = [
    # 「共 3 张」→ 「3 photos」（单复数不另作收尾，与其它分模块口径一致）
    (re.compile(r"共 (\d+) 张"), r"\1 photos"),
]

SUBS = []
