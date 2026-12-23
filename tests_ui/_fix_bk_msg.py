# -*- coding: utf-8 -*-
import io

p = r"D:\PwmVault\repo\app\screen_backup.py"
s = io.open(p, encoding="utf-8").read()
s = s.replace("self._msg_red = False", 'self._msg_kind = "ok"')
s = s.replace('self._say(msg, not ok)', 'self._say(msg, "err" if not ok else "ok")')
s = s.replace('self._say(msg, True)', 'self._say(msg, "err")')
s = s.replace('self._say("先输入那份备份当时的主密码", True)',
              'self._say("先输入那份备份当时的主密码", "err")')
# 上膛提示改成琥珀，别用红色吓人
s = s.replace('''            self._armed = snap["path"]
            self._armed_at = now + 3
            return False, f"再点一次就用 {_when(snap['mtime'])} 那份覆盖现在这条库"''',
              '''            self._armed = snap["path"]
            self._armed_at = now + 3
            tip = f"再点一次就用 {_when(snap['mtime'])} 那份覆盖现在这条库"
            self._say(tip, "warn")
            return False, tip''')
io.open(p, "w", encoding="utf-8", newline="\n").write(s)
print("patched")
