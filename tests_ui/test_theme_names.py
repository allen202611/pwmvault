"""扫一遍 app/*.py：用到的 C_* / font_* / paint_* 是不是真在文件里导入了。

这条测试是补课：两次都是「新加的绘制分支引用了没 import 的颜色常量」，
而且都是只在特定状态下才走进那条分支，跑测试时恰好没踩到。
静态扫一遍，成本为零，能把这些钉死。
"""
import io
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import re
import sys

APP = os.path.join(_ROOT, "app")
sys.path.insert(0, APP)
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))

import ui_theme  # noqa: E402

# ui_theme 里真实存在的名字
EXPORTS = {n for n in dir(ui_theme) if not n.startswith("_")}
TARGETS = [n for n in EXPORTS
           if re.match(r"^(C_[A-Z0-9_]+|font_[a-z]+|paint_[a-z_]+|grain_tile|noise_tile|"
                       r"noise_layer|brushed_metal)$", n)]

def strip(src: str) -> str:
    """去掉三引号块和行尾注释，只留真代码 —— 文档里提一嘴不算使用。"""
    src = re.sub(r'"""[\s\S]*?"""', "", src)
    src = re.sub(r"\'\'\'[\s\S]*?\'\'\'", "", src)
    out = []
    for line in src.splitlines():
        i = line.find("#")
        out.append(line[:i] if i >= 0 else line)
    return "\n".join(out)


OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


used_missing = {}
for fn in sorted(os.listdir(APP)):
    if not fn.endswith(".py") or fn in ("ui_theme.py",):
        continue
    src = strip(io.open(os.path.join(APP, fn), encoding="utf-8").read())
    # 只看真正当作名字用的：前面不是 . 或字母数字
    used = set(re.findall(r"(?<![\.\w])(C_[A-Z0-9_]+|font_ui|font_num|paint_[a-z_]+)\b", src))
    # 文件里 import 了哪些
    m = re.search(r"from ui_theme import \(([^)]*)\)", src, re.S)
    imported = set()
    if m:
        for line in m.group(1).splitlines():
            line = line.split("#")[0].strip().rstrip(",")
            if line:
                imported.add(line.split(" as ")[0].strip())
    else:
        for m2 in re.finditer(r"from ui_theme import ([^\n]+)", src):
            for part in m2.group(1).split(","):
                imported.add(part.strip().split(" as ")[0])
    if "import ui_theme" in src:
        imported |= EXPORTS
    missing = {n for n in used if n in TARGETS and n not in imported}
    if missing:
        used_missing[fn] = sorted(missing)

    # 反过来：import 了但根本没用到（只是整洁问题，不算失败）
    unused = {n for n in imported if n in TARGETS and n not in used and "ui_theme" not in src[:0]}

chk("没有「用了没导入」的主题常量", not used_missing, used_missing)

# 直接点名几个高危的：这些颜色只在少数分支里出现
for name in ("C_GLOW_RED", "C_WARN", "C_DANGER", "C_OK"):
    files = []
    for fn in sorted(os.listdir(APP)):
        if not fn.endswith(".py") or fn == "ui_theme.py":
            continue
        src = strip(io.open(os.path.join(APP, fn), encoding="utf-8").read())
        if re.search(r"(?<![\.\w])%s\b" % name, src) and name in used_missing.get(fn, []):
            files.append(fn)
    chk(f"{name} 在每个用到它的文件里都导入了", not files, files)

# 所有 app 模块都能导入（不启动窗口）
sys.path.insert(0, APP)
fail = []
for fn in sorted(os.listdir(APP)):
    if fn.endswith(".py") and fn not in ("main.py",) and not fn.startswith("_"):
        mod = fn[:-3]
        try:
            __import__(mod)
        except Exception as exc:
            fail.append(f"{mod}: {exc}")
chk("每个模块都能 import", not fail, fail)

print("\n通过 %d / 失败 %d" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
