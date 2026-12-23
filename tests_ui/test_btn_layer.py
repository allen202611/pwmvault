# -*- coding: utf-8 -*-
"""统一按钮层（0.7.20）：四态、点击闸门、以及"不许绕过基类自己画按钮"。

四道闸：
  A. BtnLayer 状态机与点击闸门（禁用的键 press/release 一律 None）
  B. paint_btn 画得出四态，且四态互相可区分（禁用最暗、按下比常态暗）
  C. 静态契约：凡是用 paint_btn 的页面，必须持有 BtnLayer 且在 mousePressEvent
     里走 self._btn.press(...) 这道闸门；原生按钮一律用 btn_qss，不许内联 QSS
  D. 实页面断言：空回收站时"清空回收站"是禁用态，点它不触发任何信号
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP.parent / "PwmVault"))

from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import ui_theme as T  # noqa: E402
import ui_widgets as UW  # noqa: E402

FAILS: list[str] = []
CHECKS = 0


def ck(name: str, cond: bool, detail: str = "") -> None:
    global CHECKS
    CHECKS += 1
    if not cond:
        FAILS.append(f"{name} {detail}")


# ---------------------------------------------------------------- A 状态机
def test_layer() -> None:
    L = UW.BtnLayer()
    L.add("ok", QRect(10, 10, 100, 40))
    L.add("no", QRect(10, 60, 100, 40), enabled=False)

    ck("A1 登记", set(L.keys()) == {"ok", "no"}, str(L.keys()))
    ck("A2 命中", L.hit(QPoint(50, 20)) == "ok")
    ck("A3 命中禁用键也能被他识别（只为画悬停）", L.hit(QPoint(50, 70)) == "no")
    ck("A4 常态", L.state("ok") == T.BTN_NORMAL)
    ck("A5 禁用态", L.state("no") == T.BTN_DISABLED)

    # 悬停
    ck("A6 悬停变化", L.hot(QPoint(50, 20)))
    ck("A7 悬停态", L.state("ok") == T.BTN_HOVER)
    ck("A8 悬停不动则不重画", not L.hot(QPoint(50, 20)))
    # 悬停到禁用键：仍是禁用态，不给 hover 假象
    L.hot(QPoint(50, 70))
    ck("A9 禁用不响应悬停", L.state("no") == T.BTN_DISABLED)

    # 点击闸门：启用的键可以点
    ck("A10 按下启用键", L.press(QPoint(50, 20)) == "ok")
    ck("A11 按下态", L.state("ok") == T.BTN_PRESSED)
    ck("A12 原地抬起算点击", L.release(QPoint(50, 20)) == "ok")
    ck("A13 抬起后回常态", L.state("ok") == T.BTN_NORMAL)

    # 点完滑走再抬起 = 取消
    L.press(QPoint(50, 20))
    ck("A14 滑走不触发", L.release(QPoint(400, 400)) is None)

    # 禁用键：按不下去、也抬不出一声
    ck("A15 禁用按下返回 None", L.press(QPoint(50, 70)) is None)
    ck("A16 禁用抬起返回 None", L.release(QPoint(50, 70)) is None)
    ck("A17 禁用点完仍是禁用", L.state("no") == T.BTN_DISABLED)

    # 运行时切禁用：已按下的也要作废
    L.press(QPoint(50, 20))
    L.set_enabled("ok", False)
    ck("A18 中途禁用后抬起不算点击", L.release(QPoint(50, 20)) is None)
    ck("A19 运行时禁用态", L.state("ok") == T.BTN_DISABLED)
    L.set_enabled("ok", True)

    # 空白处不命中
    ck("A20 空白不命中", L.press(QPoint(400, 400)) is None)
    L.clear()
    ck("A21 清空", L.keys() == [])


# ---------------------------------------------------------------- B 绘制
def _render(state: str, accent: bool = False) -> QImage:
    img = QImage(220, 60, QImage.Format.Format_ARGB32)
    img.fill(QColor("#101317"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    T.paint_btn(p, QRect(0, 0, 220, 56), "保存", state=state, accent=accent,
                font=T.font_ui(17, 800))
    p.end()
    return img


def _mean(img: QImage, rect: QRect) -> float:
    tot = 0
    n = 0
    for y in range(rect.top(), rect.bottom() + 1):
        for x in range(rect.left(), rect.right() + 1):
            c = img.pixelColor(x, y)
            tot += c.red() + c.green() + c.blue()
            n += 1
    return tot / max(1, n) / 3.0


def test_paint() -> None:
    states = (T.BTN_NORMAL, T.BTN_HOVER, T.BTN_PRESSED, T.BTN_DISABLED)
    imgs = {}
    for s in states:
        try:
            imgs[s] = _render(s)
        except Exception as e:                     # noqa: BLE001
            ck(f"B 绘制 {s}", False, repr(e))
            return
    # 四态两两不同（顶部一带是底板色，最敏感）
    band = QRect(60, 4, 100, 12)
    vals = {s: _mean(imgs[s], band) for s in states}
    ck("B1 悬停比常态亮", vals[T.BTN_HOVER] > vals[T.BTN_NORMAL] + 0.5,
       f"{vals[T.BTN_HOVER]:.1f} vs {vals[T.BTN_NORMAL]:.1f}")
    ck("B2 按下比常态暗", vals[T.BTN_PRESSED] < vals[T.BTN_NORMAL] - 0.5,
       f"{vals[T.BTN_PRESSED]:.1f} vs {vals[T.BTN_NORMAL]:.1f}")
    ck("B3 禁用比常态暗", vals[T.BTN_DISABLED] < vals[T.BTN_NORMAL] - 1,
       f"{vals[T.BTN_DISABLED]:.1f} vs {vals[T.BTN_NORMAL]:.1f}")
    # 灯管：accent 常态左侧有绿光，禁用时整根不画
    on = _render(T.BTN_NORMAL, accent=True)
    off = _render(T.BTN_DISABLED, accent=True)
    tube = QRect(0, 12, 6, 32)
    ck("B4 禁用去灯管", _mean(off, tube) < _mean(on, tube) - 2,
       f"{_mean(off, tube):.1f} vs {_mean(on, tube):.1f}")
    # 文字：禁用态用灰字，不许还是亮白
    words = QRect(70, 20, 80, 22)
    ck("B5 禁用字变灰", _mean(imgs[T.BTN_DISABLED], words) < _mean(imgs[T.BTN_NORMAL], words) - 1)


# ---------------------------------------------------------------- C 静态契约
BTN_QSS = re.compile(r'QPushButton\s*\{')
PAINT_BTN = re.compile(r"paint_btn\(")


def test_contract() -> None:
    # 页面 = screen_*.py / lock_prefs.py / photo_widgets.py；ui_theme 与 ui_widgets
    # 本身就是这一层，不参与"是否绕过基类"的判定
    pages_all = sorted(APP.glob("*.py"))
    is_layer = {"ui_theme.py", "ui_widgets.py"}
    pages = [p for p in pages_all
             if p.name not in is_layer and PAINT_BTN.search(p.read_text(encoding="utf-8"))]
    ck("C0 至少有个页面在用 paint_btn", len(pages) >= 8, f"只有 {len(pages)} 个")
    for f in pages:
        src = f.read_text(encoding="utf-8")
        ck(f"C1 {f.name} 用 BtnLayer", "BtnLayer(" in src)
        ck(f"C2 {f.name} 走点击闸门", "self._btn.press(" in src)
        ck(f"C3 {f.name} 无内联按钮 QSS", not BTN_QSS.search(src))
    # 原生按钮统一用 btn_qss
    for f in pages_all:
        if f.name in is_layer:
            continue
        ck(f"C4 {f.name} 无内联按钮 QSS",
           not BTN_QSS.search(f.read_text(encoding="utf-8")))

    # 绕过基类的残留：同一函数里既有键帽底板绘制又有居中字 = 自己画按钮
    sys.path.insert(0, str(APP))          # 临时置顶，finally 里摘掉，保持 path 平衡
    try:
        import ast

        bad: list[str] = []
        fill = re.compile(r"\b(paint_panel|paint_bevel|paint_inset|drawRoundedRect|fillRect)\s*\(")
        for f in sorted(APP.glob("*.py")):
            if f.name in is_layer:
                continue                      # ui_theme / ui_widgets 就是这一层本身
            src = f.read_text(encoding="utf-8")
            tree = ast.parse(src)
            lines = src.splitlines()
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef):
                    continue
                start = min(getattr(n, "lineno", node.lineno) for n in ast.walk(node))
                end = max(getattr(n, "end_lineno", node.lineno) or node.lineno
                          for n in ast.walk(node))
                seg = lines[start - 1:end]
                body = "\n".join(seg)
                if "paint_btn(" in body:
                    continue                  # 这个函数已经走统一绘制入口
                if any(fill.search(ln) for ln in seg) and any("AlignCenter" in ln for ln in seg):
                    bad.append(f"{f.name}:{node.name}")
        # 允许清单：逐个读过源码，确实不是按钮（不是"懒得改"）。
        # 判定口径：底板是空态框/徽章/标签片，字是说明或标签，点它不触发任何动作。
        ALLOW = {
            # 列表托盘底色 + 空态提示字：fillRect 铺的是容器背景，drawText 是说明文字，都不响应点击
            "screen_list.py:_paint_rows",
            # 徽章 / 标签 / 浮层：只显示，点击由所在整行或其它热区处理
            "screen_list.py:_paint_backer",      # 赞助者徽章
            "screen_list.py:_paint_doc_row",     # 到期徽章
            "screen_list.py:_paint_item_row",    # 到期徽章 + 2FA 标签
            "screen_list.py:_paint_detail",      # 附加登录方式标签片
            "screen_list.py:_paint_toast",       # 浮层提示条
            "screen_list.py:_paint_tag_filter",  # 标签筛选片（行内标签）
            # 另一类控件 / 控件内图标位
            "screen_settings.py:_paint_entry",   # 整行入口（› 是行尾图标，不是独立键）
            "screen_settings.py:_paint_support_bar",  # 整条暖色支持条，一个热区
            "screen_edit.py:paintEvent",         # 选择器空态文案 / 照片条占位与「＋ 加照片」格
            "photo_widgets.py:paintEvent",       # 照片缩略图、占位虚线框、n/N 计数
        }
        resid = [b for b in bad if b not in ALLOW]
        ck("C5 无绕过基类的自绘按钮", not resid, "残留：" + ", ".join(resid[:12]))
        stale = [a for a in ALLOW if a not in bad]
        ck("C5b 允许清单没有过期条目", not stale, "该删：" + ", ".join(stale[:8]))

        # C6 首帧一致性：paint 里读 state() 的类，paint 自己必须刷新登记。
        # 否则「先画、后喂鼠标」的那一帧会拿空键层当全 normal 画出来，
        # 禁用键在首帧长得像能点（0.7.20 找回页「发到邮箱」踩过这个坑）。
        missed: list[str] = []
        for f in sorted(APP.glob("*.py")):
            if f.name in is_layer:
                continue
            src = f.read_text(encoding="utf-8")
            tree = ast.parse(src)
            for cls in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
                funcs = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}
                if "paintEvent" not in funcs:
                    continue
                body = ast.get_source_segment(src, funcs["paintEvent"]) or ""
                if "_btn.state(" not in body and "paint_btn(" not in body:
                    continue
                regs = [nm for nm, n in funcs.items()
                        if "_btn.add(" in (ast.get_source_segment(src, n) or "")]
                if ("_btn.add(" in body) or any(f"self.{nm}(" in body for nm in regs):
                    continue
                missed.append(f"{f.name}:{cls.name}.paintEvent")
        ck("C6 paint 自己刷新按钮登记（首帧终态正确）", not missed,
           "没刷新：" + ", ".join(missed[:10]))
    finally:
        sys.path.pop(0)


# ---------------------------------------------------------------- D 真实页面
def test_trash_disabled_click() -> None:
    import screen_trash as ST

    class FakeVault:
        def __init__(self):
            self.data = {"entries": [], "trash": []}

        def trash_items(self):
            return []

        def save(self):
            pass

        def audit(self, *a, **k):
            pass

    panel = ST.TrashPanel(vault=FakeVault())
    fired: list[str] = []
    panel.purged.connect(lambda: fired.append("purged"))
    panel.restored.connect(lambda: fired.append("restored"))
    panel.closed.connect(lambda: fired.append("closed"))

    ck("D1 空库时清空是禁用", not panel._btn.enabled("purge"))
    center = panel.PURGE_BTN.center()
    ck("D2 禁用键按不下去", panel._btn.press(center) is None)

    # 真模拟一次点击：走 mousePressEvent → 闸门返回 None → 不该有任何动作
    from PySide6.QtGui import QMouseEvent

    ev = QMouseEvent(QMouseEvent.Type.MouseButtonPress, center.toPointF(),
                     QPoint(center.x(), center.y()), Qt.MouseButton.LeftButton,
                     Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    before_armed = panel._armed
    panel.mousePressEvent(ev)
    ck("D3 禁用点击零副作用", not fired and panel._armed == before_armed,
       f"fired={fired} armed={panel._armed}")

    # 反过来：有内容时清空键必须能点（第一次点是"确认"这一步）
    class FakeVault2(FakeVault):
        def trash_items(self):
            return [{"id": "a", "title": "旧条目", "account": "x"}]

    panel2 = ST.TrashPanel(vault=FakeVault2())
    fired2: list[str] = []
    panel2.purged.connect(lambda: fired2.append("purged"))
    ck("D4 有内容时清空可点", panel2._btn.enabled("purge"))
    ck("D5 可点键 press 返回键名", panel2._btn.press(center) == "purge")
    panel2.mousePressEvent(ev)
    ck("D6 可点键第一次点击进入确认", panel2._armed > 0 and not fired2)


def test_first_paint_states() -> None:
    """首帧：不给任何鼠标事件，只 grab()（强制 paintEvent），键层就该是终态。"""
    import screen_recover as SR
    import screen_support as SP

    rec = SR.RecoverPanel()
    rec.grab()
    ck("D7 找回页首帧就登记了 7 个键", len(rec._btn.keys()) == 7, str(rec._btn.keys()))
    ck("D8 没设救援码 → 发到邮箱首帧即禁用",
       rec._btn.state("mail") == "disabled")
    ck("D9 没设救援码 → 存成文件首帧即禁用",
       rec._btn.state("file") == "disabled")
    ck("D10 同状态下生成救援码可点", rec._btn.state("gen") == "normal")
    ck("D11 禁用键首帧按不下去", rec._btn.press(rec.MAIL_BTN.center()) is None)

    sup = SP.SupportPanel()
    sup._data = dict(sup._data)
    sup._data["ok"] = False
    sup.grab()
    ck("D12 支持页链接校验未过 → 打开捐赠页首帧禁用",
       sup._btn.state("open") == "disabled")
    sup._data["ok"] = True
    sup.grab()
    ck("D13 校验通过后重画即变可点", sup._btn.state("open") == "normal")


def main() -> int:
    app = QApplication.instance() or QApplication([])
    test_layer()
    test_paint()
    test_contract()
    test_trash_disabled_click()
    test_first_paint_states()
    del app
    if FAILS:
        print(f"按钮层：{CHECKS - len(FAILS)}/{CHECKS} 通过，失败 {len(FAILS)} 条")
        for f in FAILS:
            print("  FAIL", f)
        return 1
    print(f"按钮层：{CHECKS}/{CHECKS} 全通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
