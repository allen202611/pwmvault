import io, re

p = r"D:\PwmVault\repo\app\screen_lock.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"

s = s.replace(
    "        if not self._bar.state_unlocked:" + nl,
    "        if not getattr(self, \"_is_unlocked\", False):" + nl)

# 跟踪解锁态
s = s.replace(
    "        self._bar.set_state(False, \"已解锁\", C_GLOW)" + nl,
    "        self._bar.set_state(False, \"已解锁\", C_GLOW)" + nl +
    "        self._is_unlocked = True" + nl, 1)
s = s.replace(
    "        self._bar.set_state(True, \"已锁定\", C_DANGER)" + nl + "        self._gauges.set_items(self._gauge_items(False))",
    "        self._bar.set_state(True, \"已锁定\", C_DANGER)" + nl + "        self._is_unlocked = False" + nl +
    "        self._gauges.set_items(self._gauge_items(False))", 1)

io.open(p, "w", encoding="utf-8", newline="").write(s)
print("done")
