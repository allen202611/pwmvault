# -*- coding: utf-8 -*-
"""修 lastUsed / lastUsedAt 两套字段：
   1) mark_used 双写，老读法（lastUsed）和新写字段（lastUsedAt）都能取到
   2) upsert 替换同 id 条目时，别把"上次用过"丢掉（UI 传来的 entry 没这个键）
真 bug：编辑一次条目 → 上次用过被抹平。
"""
import io

p = r"D:\PwmVault\repo\PwmVault\pwm\vault.py"
s = io.open(p, encoding="utf-8").read()

old_upsert = '''                if old_pwd and old_pwd != new_pwd:
                    if not hist or hist[-1].get("password") != old_pwd:
                        hist.append({"password": old_pwd, "changedAt": fmt.now_iso()})
                entry["history"] = hist[-MAX_HISTORY:]
                items[idx] = entry'''
new_upsert = '''                if old_pwd and old_pwd != new_pwd:
                    if not hist or hist[-1].get("password") != old_pwd:
                        hist.append({"password": old_pwd, "changedAt": fmt.now_iso()})
                entry["history"] = hist[-MAX_HISTORY:]
                # "上次用过"是运行时记的，编辑表单不带着它：
                # 直接整条替换会把它抹平（真 bug，改一次密码就等于没用过），这里补回
                for _k in ("lastUsed", "lastUsedAt"):
                    if not entry.get(_k) and item.get(_k):
                        entry[_k] = item[_k]
                items[idx] = entry'''
assert old_upsert in s
s = s.replace(old_upsert, new_upsert)

old_mark = '''        entry["lastUsed"] = fmt.now_iso()
        self.save()'''
new_mark = '''        now = fmt.now_iso()
        # 两套字段都写：网页版读 lastUsed，桌面端读 lastUsedAt
        entry["lastUsed"] = now
        entry["lastUsedAt"] = now
        self.save()'''
assert old_mark in s
s = s.replace(old_mark, new_mark)

io.open(p, "w", encoding="utf-8", newline="\n").write(s)
print("vault.py patched")
