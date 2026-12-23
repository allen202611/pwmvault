"""支持作者：摘要口径、篡改识别、空态渲染。

跑法（离屏）：
  $env:QT_QPA_PLATFORM='offscreen'; python tests_ui\test_donate.py
"""

from __future__ import annotations

import importlib
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
sys.path.insert(0, APP)
sys.path.insert(0, os.path.join(ROOT, "build"))

fails: list[str] = []
count = 0


def chk(name: str, cond: bool, extra: str = "") -> None:
    global count
    count += 1
    if cond:
        print(f"  ok   {name}")
    else:
        fails.append(name)
        print(f"  FAIL {name} {extra}")


def with_config(**kw):
    """临时替换 donate_config，返回重新加载后的 donate 模块。"""
    mod = types.ModuleType("donate_config")
    mod.DONATE_URL = kw.get("url", "")
    mod.DONATE_NOTE = kw.get("note", "")
    mod.DONATE_QR_B64 = kw.get("qr", "")
    mod.DONATE_DIGEST = kw.get("digest", "")
    sys.modules["donate_config"] = mod
    if "donate" in sys.modules:
        return importlib.reload(sys.modules["donate"])
    import donate

    return donate


def main() -> int:
    import hashlib
    import json

    print("\n[1 摘要口径两边一致]")
    import make_donate

    cfg = {"url": "https://afdian.net/a/example", "qr": "iVBORw0KGgo=", "note": "谢谢"}
    a = make_donate.digest_of(cfg)
    b = hashlib.sha256(json.dumps(cfg, ensure_ascii=False, sort_keys=True,
                                  separators=(",", ":")).encode("utf-8")).hexdigest()
    chk("构建脚本与手算一致", a == b, f"{a} != {b}")

    d = with_config(url=cfg["url"], qr=cfg["qr"], note=cfg["note"], digest=a)
    chk("运行时算出的摘要与构建时一致", d.digest_of(d.payload()) == a)

    print("\n[2 未配置走空态]")
    d = with_config()
    ok, why = d.verify()
    chk("没链接也没码 → 未配置", (ok, why) == (False, "未配置"), why)
    chk("info 里也不会报通过", d.info()["ok"] is False)
    chk("空 base64 不会出图", d.split_qr("") is None)

    print("\n[3 篡改识别]")
    d = with_config(url="https://afdian.net/a/example", digest=a)
    ok, why = d.verify()
    chk("摘要对不上就停用", (ok, why) == (False, "摘要不符"), why)

    d = with_config(url="https://afdian.net/a/example",
                    digest=hashlib.sha256(json.dumps(
                        {"url": "https://afdian.net/a/example", "qr": "", "note": ""},
                        ensure_ascii=False, sort_keys=True,
                        separators=(",", ":")).encode("utf-8")).hexdigest())
    ok, why = d.verify()
    chk("改回正确摘要就通过", (ok, why) == (True, "通过"), why)

    bad = "javascript:alert(1)"
    d = with_config(url=bad, digest=hashlib.sha256(json.dumps(
        {"url": bad, "qr": "", "note": ""}, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8")).hexdigest())
    ok, why = d.verify()
    chk("非 http(s) 链接被拒", ok is False and "http" in why, why)

    print("\n[4 界面空态能画出来]")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    d = with_config()
    import screen_support

    importlib.reload(screen_support)
    panel = screen_support.SupportPanel()
    panel.refresh()
    pm = panel.grab()
    chk("760x1340 面板能出图", not pm.isNull() and pm.width() == 760, str(pm.size()))
    chk("没有收款码时状态是未配置", "未配置" in (panel._data.get("why") or ""))

    panel._open()
    chk("未通过校验时点打开只提示不跳转", "停用" in panel._toast, panel._toast)
    panel.deleteLater()
    app.processEvents()

    print("\n[5 配好链接：点「打开捐赠页」把 URL 交给系统浏览器]")
    good = "https://afdian.com/a/lei13069937"
    digest_good = hashlib.sha256(json.dumps(
        {"url": good, "qr": "", "note": ""}, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8")).hexdigest()
    d = with_config(url=good, digest=digest_good)
    ok, why = d.verify()
    chk("配好链接后校验通过", (ok, why) == (True, "通过"), why)

    importlib.reload(screen_support)
    panel2 = screen_support.SupportPanel()
    panel2.refresh()
    opened: list[str] = []
    from PySide6.QtGui import QDesktopServices

    _orig_open = QDesktopServices.openUrl

    def _fake_open(url):
        opened.append(url.toString())
        return True

    QDesktopServices.openUrl = staticmethod(_fake_open)
    try:
        panel2._open()
    finally:
        QDesktopServices.openUrl = _orig_open
    chk("交给浏览器的正是那条 https 链接", opened == [good], opened)
    panel2.deleteLater()
    app.processEvents()

    print("\n[7 面板上画的每句中文都得有英文词条（英文界面不能露出中文）]")
    import re

    import lang_en

    src = open(os.path.join(APP, "screen_support.py"), encoding="utf-8").read()
    # 只挑单行字面量（跨行的代码段一律不算文案）
    raw = set(re.findall(r'"([^"\\\n]{2,60})"', src))
    cand = {s for s in raw if re.search(r"[\u4e00-\u9fff]", s)}
    skip = {"摘要不符", "缺少摘要"}        # 只进日志，不上屏
    missing = sorted(s for s in cand
                     if s not in skip and s not in lang_en.EN)
    chk("没有漏登记的界面文案", not missing, "缺：" + "、".join(missing))
    chk("界面文案条数合理", len(cand) >= 10, str(len(cand)))


    print("\n[6 仓库里的出包配置不能是空的（上次「支持作者」打不开就是这里空着）]")
    for k in ("donate", "donate_config"):
        sys.modules.pop(k, None)
    import donate as real_donate

    real = real_donate.info()
    chk("donate_config 里已配链接", bool(real.get("url")), real)
    chk("链接是 https", str(real.get("url", "")).startswith("https://"), real.get("url"))
    chk("摘要与当前配置一致（verify 通过）", bool(real.get("ok")), real.get("why"))

    print(f"\n通过 {count - len(fails)} 项，失败 {len(fails)} 项")
    if fails:
        print("失败：" + "、".join(fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
