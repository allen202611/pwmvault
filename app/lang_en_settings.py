"""设置页新增文案表（中文原文 → English）。

维护约定同 lang_en.py：键照抄界面原样中文；本模块只收设置页本轮新增的句子，
既有句子仍登记在 lang_en.py。被 lang_en.py 在启动时合并进主词典。

模块级暴露三个变量：EN / RULES / SUBS（RULES、SUBS 暂时为空，留作后续拼串规则）。
"""

import re

EN = {
    # ---- 分组标题 ----
    "一、使用习惯": "Preferences",
    "二、证件与照片": "IDs & Photos",
    "三、跟巧手联动": "Link with Qiaoshou",
    "四、给 AI 用": "For AI",
    "允许 AI 调用": "Allow AI access",
    "允许读密码": "Allow reading passwords",
    "本机桥：MCP / HTTP / 命令行": "Local bridge: MCP / HTTP / CLI",
    "关掉后 AI 只拿得到条目名": "Off: AI only sees entry names",
    "一键接入 AI 客户端": "Connect AI clients",
    "五、入口": "Entry",

    # ---- 证件与照片 ----
    "证件集": "ID Set",
    "证件号码与证件样式按地区匹配": "ID numbers and layouts match the region",
    "跟随语言": "Follow language",
    "中国大陆": "Chinese Mainland",
    "台湾地区": "Taiwan Region",
    "国际": "International",
    "列表显示缩略图": "Show thumbnails in list",
    "关掉更省内存，列表只剩文字": "Off: text only, lighter on memory",
    "照片保留原图": "Keep original photos",
    "关：只存压缩版，库更小": "Off: keep compressed copies only, smaller vault",

    # ---- 跟巧手联动 ----
    "自动导出给巧手": "Auto-export to Qiaoshou",
    "库里每次保存后，把 .pvault 直拷一份给巧手读":
        "After every save, copy the .pvault straight to Qiaoshou",
    "（未设置目录）": "No folder set",
    "当前目录": "Current folder",
    "选目录": "Pick folder",
    "打开镜像目录": "Open mirror folder",
    "一键联动巧手": "Link to Qiaoshou",
    "打开": "Open",
    "打开目录": "Open folder",
    "解除": "Unlink",

    # ---- 入口 ----
    "文件加密": "File encryption",
    "把任意文件单独加密封存": "Seal any file in its own encrypted box",
}

# 整句正则规则（先具体后笼统）：本轮无拼串句子，留空表位。
RULES: list[tuple[re.Pattern, str]] = []

# 句内片段替换：本轮无，留空表位。
SUBS: list[tuple[re.Pattern, str]] = []
