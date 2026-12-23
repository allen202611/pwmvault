# -*- coding: utf-8 -*-
"""字号下限保护（0.7.20）：小屏缩到 0.74 时最小级必须抬到 17，屏幕实数 ≥12px。

不重排布局，只加物理字号下限：ui_theme.min_level() 按当前渲染缩放选最小级，
snap_px 落点再夹到这一级。这里把 1080 单屏、0.8 缩放、竖屏 1.0 全钉死。
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))) + r"\app")

import ui_theme as T  # noqa: E402

FAILS: list[str] = []
CHECKS = 0


def ck(name: str, cond: bool, detail: str = "") -> None:
    global CHECKS
    CHECKS += 1
    if not cond:
        FAILS.append(f"{name} {detail}")


def main() -> int:
    old = T.render_scale()
    try:
        # ---- 1. 各级缩放下，最小字落到屏幕上的物理像素都 ≥12 ----
        for s in (1.0, 0.95, 0.9, 0.85, 0.8, 0.78, 0.776, 0.74, 0.70, 0.66, 0.62):
            T.set_render_scale(s)
            lvl = T.min_level()
            phys = lvl * s
            ck(f"下限@{s}", phys >= T.MIN_READABLE_PX - 1e-6,
               f"min_level={lvl} × {s} = {phys:.2f} < 12")
            f = T.font_ui(15)
            ck(f"font_ui(15)@{s}", f.pixelSize() * s >= T.MIN_READABLE_PX - 1e-6,
               f"pixelSize={f.pixelSize()} × {s} = {f.pixelSize() * s:.2f}")
            # 全阶梯任何一级都不许低于下限
            for size in (10, 12, 15, 17, 20, 23, 27, 32, 40):
                px = T.font_ui(size).pixelSize()
                ck(f"any({size})@{s}", px * s >= T.MIN_READABLE_PX - 1e-6,
                   f"{size}→{px}px × {s} = {px * s:.2f}")

        # ---- 2. 具体档位：1080 单屏 0.74 必须抬到 17 级（17×0.74=12.58）----
        T.set_render_scale(0.74)
        ck("1080单屏最小级", T.min_level() == 17, f"得到 {T.min_level()}")
        ck("1080单屏物理", abs(T.min_physical_px() - 12.58) < 0.01,
           f"得到 {T.min_physical_px()}")
        ck("1080单屏→字号", T.font_ui(15).pixelSize() == 17,
           f"得到 {T.font_ui(15).pixelSize()}")

        T.set_render_scale(0.8)
        ck("0.8缩放最小级", T.min_level() == 15, f"得到 {T.min_level()}")
        ck("0.8缩放物理", abs(T.min_physical_px() - 12.0) < 0.01,
           f"得到 {T.min_physical_px()}")

        # ---- 3. 竖屏 1.0：阶梯原样，不许多抬 ----
        T.set_render_scale(1.0)
        ck("1.0最小级", T.min_level() == 15, f"得到 {T.min_level()}")
        ck("1.0五档", tuple(T.font_ui(v).pixelSize() for v in (15, 17, 20, 23, 27))
           == (15, 17, 20, 23, 27))

        # ---- 4. 抬级只抬下限，标题级不许被带着动 ----
        T.set_render_scale(0.74)
        ck("标题仍27", T.font_ui(27).pixelSize() == 27,
           f"得到 {T.font_ui(27).pixelSize()}")
        ck("分区仍23", T.font_ui(23).pixelSize() == 23)
        # 抬级后阶梯仍然单调
        seq = [T.font_ui(v).pixelSize() for v in (15, 17, 20, 23, 27)]
        ck("单调", seq == sorted(seq) and len(set(seq)) >= 4, str(seq))

        # ---- 5. 极端缩放：不许崩，也不许超出最高级 ----
        for s in (0.5, 0.3, 0.05):
            T.set_render_scale(s)
            ck(f"极端@{s}", T.min_level() <= T.L_LADDER[-1], str(T.min_level()))
        T.set_render_scale(0)
        ck("非法缩放回退", T.render_scale() == 1.0)
    finally:
        T.set_render_scale(old)

    if FAILS:
        print(f"字号下限：{CHECKS - len(FAILS)}/{CHECKS} 通过，失败 {len(FAILS)} 条")
        for f in FAILS:
            print("  FAIL", f)
        return 1
    print(f"字号下限：{CHECKS}/{CHECKS} 全通过（0.74 → 17 级 = 12.58px）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
