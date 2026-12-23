"""字号阶梯断言（0.7.19 起：全应用只有 5 级字号，禁止任意字号）。

四道闸：
  1. 阶梯本身自洽：五级、最小级在 0.8 缩放下 ≥12px、最大/最小 ≤1.9；
  2. 三个入口（font_ui / font_px / font_num）出来的 pixelSize 一定落在阶梯上，
     字重也按层级收敛（小字不许自己加粗）；
  3. 静态扫描 app/*.py：没有绕过入口直接 setPixelSize / setPointSize 的地方；
  4. 弱化字色 C_TEXT_OFF 对面板底色的对比度 ≥4.5:1（15px 是辅助说明的落脚点）。
"""
import io
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import re
import sys

APP = os.path.join(_ROOT, "app")
sys.path.insert(0, APP)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication    # noqa: E402

_app = QApplication.instance() or QApplication([])

import ui_theme as T                          # noqa: E402

OK, FAIL = [], []


def chk(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + str(extra)) if extra else ""))


def strip(src: str) -> str:
    """去掉三引号块与行尾注释，只留真代码。"""
    src = re.sub(r'"""[\s\S]*?"""', "", src)
    src = re.sub(r"'''[\s\S]*?'''", "", src)
    out = []
    for line in src.splitlines():
        i = line.find("#")
        out.append(line[:i] if i >= 0 else line)
    return "\n".join(out)


# ---------------------------------------------------------------- 1. 阶梯自洽
LAD = tuple(T.L_LADDER)
chk("阶梯是五级", len(LAD) == 5, LAD)
chk("阶梯严格递增", all(b > a for a, b in zip(LAD, LAD[1:])), LAD)
chk("最小级在 0.8 缩放下 ≥12px", LAD[0] * 0.8 >= 12.0, LAD[0] * 0.8)
chk("最大/最小 ≤1.9", LAD[-1] / LAD[0] <= 1.9, round(LAD[-1] / LAD[0], 2))
chk("常量解包一致", (T.L_AUX, T.L_BODY, T.L_EMPH, T.L_SECTION, T.L_TITLE) == LAD)

# ---------------------------------------------------------------- 2. 入口收敛
sizes_seen = set()
for probe in range(6, 48):
    for fn in (T.font_ui, T.font_px, T.font_num):
        px = fn(probe).pixelSize()
        sizes_seen.add(px)
chk("任意入参渲染出来都在阶梯上", sizes_seen <= set(LAD), sorted(sizes_seen))

weights = set()
for px in LAD:
    for w in (400, 500, 600, 700, 800):
        f = T.font_ui(px, w)
        got = f.weight()
        weights.add(int(got))
        want = T.snap_weight(px, w)
        if int(got) != want:
            chk(f"{px}px / 入参 {w} 字重收敛", False, f"得到 {int(got)} 应为 {want}")
chk("字重只出现 400/600/700/800", weights <= {400, 600, 700, 800}, sorted(weights))
chk("辅助说明级永远是常规字重",
    all(T.font_ui(T.L_AUX, w).weight() == 400 for w in (400, 500)))
chk("正文级最多半粗", T.font_ui(T.L_BODY, 800).weight() == 600)
chk("大标题级固定 800", T.font_ui(T.L_TITLE, 400).weight() == 800)

# ---------------------------------------------------------------- 3. 静态扫描
bypass = {}
used_sizes = {}
for fn in sorted(os.listdir(APP)):
    if not fn.endswith(".py") or fn == "ui_theme.py":
        continue
    src = strip(io.open(os.path.join(APP, fn), encoding="utf-8").read())
    if re.search(r"\.setPixelSize\(|\.setPointSize\(", src):
        bypass[fn] = "直接设了字号，绕过阶梯入口"
    for m in re.finditer(r"\bfont_(?:ui|px|num)\(\s*(\d+)", src):
        used_sizes.setdefault(int(m.group(1)), 0)
        used_sizes[int(m.group(1))] += 1
chk("没有绕过入口直接设字号", not bypass, bypass)

snapped = {T.snap_px(s) for s in used_sizes}
chk("源码里写死的字号吸附后全覆盖在阶梯内", snapped <= set(LAD), sorted(snapped))
print("      源码字号直方图：",
      "  ".join(f"{s}px×{n}" for s, n in sorted(used_sizes.items())))

# ---------------------------------------------------------------- 4. 对比度
def _lum(c):
    def f(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c.red()) + 0.7152 * f(c.green()) + 0.0722 * f(c.blue())


def ratio(a, b):
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


r_off = ratio(T.C_TEXT_OFF, T.C_PANEL)
chk("C_TEXT_OFF 对面板底 ≥4.5:1", r_off >= 4.5, round(r_off, 2))
r_dim = ratio(T.C_TEXT_DIM, T.C_PANEL)
chk("C_TEXT_DIM 对面板底 ≥4.5:1", r_dim >= 4.5, round(r_dim, 2))

print("\n通过 %d / 失败 %d" % (len(OK), len(FAIL)))
if FAIL:
    print("失败项：", FAIL)
    sys.exit(1)
