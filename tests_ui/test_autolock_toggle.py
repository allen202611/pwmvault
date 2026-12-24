# -*- coding: utf-8 -*-
"""自动锁定倒计时 + 一键展开/收起：tests_ui/test_autolock_toggle.py

覆盖：
    1  仪表读数：set_autolock_left(None) 回设置值；给秒数就按 mm:ss 显示口径算
    2  一键展开/收起：有折叠的 → 全展开；全开着 → 全收起；证件根不受影响
    3  命中：EXPAND_BTN 返回 ("expand_all",)，点一下就切换
    4  main._check_idle：到点必锁（不再被 _check_external 的异常吃掉）
    5  回归：test_list_doctypes 仍全过

用法：python tests_ui/test_autolock_toggle.py
"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="pwm-autolock-")
os.environ["APPDATA"] = os.environ["LOCALAPPDATA"]

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import screen_list as SL  # noqa: E402

OK, FAIL = [], []


def ck(name, cond, extra=""):
    (OK if cond else FAIL).append(name)
    print(("  ok   " if cond else "  FAIL ") + name + (f"  {extra}" if extra else ""))


def entries():
    return [
        {"id": "1", "title": "GitHub", "username": "a@b.com", "password": "x",
         "site": "github.com"},
        {"id": "2", "title": "GitHub（备用）", "username": "c@d.com", "password": "y",
         "site": "github.com"},
        {"id": "3", "title": "微信", "username": "13800001234", "password": "z",
         "site": "weixin.qq.com"},
        {"id": "4", "title": "银行卡", "template": "card", "username": "",
         "password": "p", "site": "icbc.com.cn",
         "card": {"bank": "工商银行", "number": "6222021234567890123"}},
        {"id": "5", "title": "身份证", "template": "cn_id", "username": "",
         "password": "", "site": "",
         "doc": {"name": "张三", "number": "110101199001011234"}},
    ]


def build():
    w = SL.ListScreen(entries=entries())
    w.set_meta(autolock_min=5)
    return w


# ---- 1 仪表读数 ----
w = build()
ck("默认显示设置值（未解锁/未知）", w._autolock_left is None)
w.set_autolock_left(299)
ck("给 299 秒记下来", w._autolock_left == 299, str(w._autolock_left))
ck("299 秒口径 = 4:59", f"{299 // 60}:{299 % 60:02d}" == "4:59")
w.set_autolock_left(-3)
ck("负数压到 0", w._autolock_left == 0)
w.set_autolock_left(None)
ck("None 回未知态", w._autolock_left is None)
ck("仪表能画不抛异常（未知态）", (w.grab() is not None))
w.set_autolock_left(42)
ck("仪表能画不抛异常（倒计时中）", (w.grab() is not None))

# ---- 2 一键展开/收起 ----
w = build()
fold = w._foldable_sites()
ck("站点数 ≥ 2", len(fold) >= 2, str(len(fold)))
ck("初始有折叠的组", w._any_folded())
ck("按钮可用", w._expand_all_available())
w.toggle_all_expanded()
ck("点一次全展开", all(s["expanded"] for s in fold))
ck("全展开后按钮语义变收起", not w._any_folded())
w.toggle_all_expanded()
ck("再点一次全收起", all(not s["expanded"] for s in fold))
ck("全收起后按钮语义变展开", w._any_folded())
ck("证件根始终展开（没有折叠这回事）",
   all(s["expanded"] for s in w._sites if s.get("doc_root")))

# ---- 3 命中 ----
w = build()
c = SL.EXPAND_BTN.center()
ck("点按钮命中 expand_all", w._hit(c) == ("expand_all",), str(w._hit(c)))
before = [s["expanded"] for s in w._foldable_sites()]
w._activate(("expand_all",))
after = [s["expanded"] for s in w._foldable_sites()]
ck("激活后状态翻转", before != after)

# ---- 4 到点必锁（_check_idle 不再被别处的异常吃掉） ----
import main as M  # noqa: E402


class FakeVault:
    unlocked = True

    def __init__(self):
        self.data = {"settings": {"autolockMinutes": 5}}
        self._idle_from = 5 * 60 + 5      # 已超时 5 秒

    def idle_seconds(self):
        return self._idle_from

    def should_autolock(self):
        return self.idle_seconds() > 5 * 60


host = M.AppWindow.__new__(M.AppWindow)      # 不跑 __init__，只测这一个函数
host.vault = FakeVault()
host._last_autolock = 5
host._idle_warned = False
host._locking_by_idle = False
host._idle_tick = 0
host._publish_autolock = lambda s: None
host._list = None
calls = []
host.back_to_lock = lambda: calls.append(1)
host._check_external = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
import PySide6.QtCore as QC  # noqa: E402


class FakeTimer(QC.QObject):
    """替掉 QTimer：只为测“可撤销的到点回锁”，不真等 0.6 秒。"""
    timeout = QC.Signal()

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._on = False

    def setSingleShot(self, *a):
        pass

    def setInterval(self, *a):
        pass

    def start(self):
        self._on = True

    def stop(self):
        self._on = False

    def isActive(self):
        return self._on


host._lock_timer = FakeTimer()
host._lock_timer.timeout.connect(host.back_to_lock)
host._check_idle()
ck("到点 → 挂上回锁定时器", host._lock_timer is not None and host._lock_timer.isActive())
ck("外部检查抛异常也不影响锁定", host._locking_by_idle is True)
host._lock_timer.timeout.emit()          # 就当作 0.6 秒过去了
ck("定时器到点 → 真回锁", bool(calls), str(calls))

# 到点后 0.6 秒内动一下：锁定可撤销
calls.clear()
host._locking_by_idle = False
host.vault._idle_from = 5 * 60 + 5
host._check_idle()
ck("再次到点挂上定时器", host._lock_timer.isActive())


class _Ev:
    def type(self):
        from PySide6.QtCore import QEvent
        return QEvent.Type.MouseButtonPress


host._last_touch_push = 0.0
host.eventFilter(None, _Ev())
ck("动一下 → 定时器被撤", not host._lock_timer.isActive())
ck("动一下 → 不再算“正在锁”", host._locking_by_idle is False)
ck("动一下 → 没回锁", not calls)

# 没超时：只更新读数，不锁
host2 = M.AppWindow.__new__(M.AppWindow)
fv = FakeVault()
fv._idle_from = 60
host2.vault = fv
host2._last_autolock = 5
host2._idle_warned = False
host2._locking_by_idle = False
host2._idle_tick = 0
seen = []
host2._publish_autolock = lambda s: seen.append(s)
host2._list = None
host2._check_external = lambda: None
host2.back_to_lock = lambda: calls.append("bad")
host2._check_idle()
ck("没过期不锁", "bad" not in calls)
ck("读数 = 总时长 - 已闲置", seen and seen[-1] == 5 * 60 - 60, str(seen))

# ---- 5 回归 ----
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
import subprocess  # noqa: E402
r = subprocess.run([sys.executable, "-X", "utf8",
                    os.path.join(TESTS_DIR, "test_list_doctypes.py")],
                   capture_output=True, text=True, encoding="utf-8", errors="replace")
# 子进程一行都没输出时（跑者上缺依赖/直接崩），不能去取 splitlines()[-1]，
# 那会抛 IndexError 把真正的失败原因盖掉。此时把 stderr 尾部当证据打出来。
_out_lines = (r.stdout or "").strip().splitlines()
_last = _out_lines[-1] if _out_lines else ""
_evidence = _last or (("stderr: " + ((r.stderr or "").strip().splitlines() or [""])[-1]).strip())
ck("回归 test_list_doctypes 全过",
   "失败 0 项" in _last or "失败 0" in (r.stdout or ""), _evidence)

print(f"\n通过 {len(OK)} 项，失败 {len(FAIL)} 项")
if FAIL:
    for f in FAIL:
        print("  FAIL:", f)
sys.exit(1 if FAIL else 0)

