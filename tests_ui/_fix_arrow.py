import io

p = r"D:\PwmVault\repo\app\screen_list.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"
o = '''        _arrow(p, QPoint(r.right() - 26, r.center().y()),
               site["expanded"],'''.replace("\n", nl)
n = '''        # 搜索时子项是被搜索顶着展开的，箭头也得跟着朝下，别自相矛盾
        _arrow(p, QPoint(r.right() - 26, r.center().y()),
               bool(site["expanded"] or self._query.strip()),'''.replace("\n", nl)
if o in s:
    s = s.replace(o, n, 1)
    print("OK")
else:
    print("MISS")
io.open(p, "w", encoding="utf-8", newline="").write(s)
