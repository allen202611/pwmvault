"""文件加密面板的英文文案表（中文原文 → English）。

约定与 app/lang_en.py 一致：
    键写界面上原样的中文；没收录的句子在英文模式下保持中文。
    RULES / SUBS 预留：本面板的句子都是整句，暂不需要正则与片段替换。
"""

EN = {
    # ---- 标题 / 说明 ----
    "文件加密": "File Encryption",
    "加密成 .pvault 容器，AAD 绑定 pwm-v2-file；候选目录里的文件不上传、不联网":
        "Encrypted into .pvault containers, AAD bound to pwm-v2-file; "
        "files stay local — no upload, no network",

    # ---- 按键 ----
    "加密": "Encrypt",
    "解密": "Decrypt",
    "返回": "Back",
    "用当前库密码": "Use vault password",
    "密码": "Password",
    "输入密码": "Enter password",

    # ---- 右键菜单四项 ----
    "加密成 .pvault": "Encrypt to .pvault",
    "解密 .pvault": "Decrypt .pvault",
    "隐藏原件（进回收站）": "Hide original (to recycle bin)",
    "在资源管理器打开所在文件夹": "Open folder in Explorer",

    # ---- 提示 / 错误 ----
    "密码不对": "Wrong password",
    "先加密，再隐藏原件": "Encrypt first, then hide the original",
    "请先在列表里选一个文件": "Select a file in the list first",
    "这个目录里没有文件": "No files in this folder",
    "文件已加密并隐藏原件：": "File encrypted and original hidden: ",
}

# 整句正则（先具体后笼统）；本面板暂无带数字的拼句，留空表。
RULES: list = []

# 句内片段替换；本面板暂无片段拼句，留空表。
SUBS: list = []
