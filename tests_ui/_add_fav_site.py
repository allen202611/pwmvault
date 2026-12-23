import io

p = r"D:\PwmVault\repo\app\screen_list.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"
o = '''        # 搜索时子项是被搜索顶着展开的，箭头也得跟着朝下，别自相矛盾'''
n = '''        # 折叠着也看得出这组里有收藏：箭头左边挂一颗星
        if any(it.get("fav") for it in site["items"]):
            p.setFont(font_ui(12, 700))
            p.setPen(QColor("#D9A441"))
            p.drawText(QRect(r.right() - 50, r.top(), 16, r.height()),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "★")

        # 搜索时子项是被搜索顶着展开的，箭头也得跟着朝下，别自相矛盾'''
o, n = o.replace("\n", nl), n.replace("\n", nl)
if o in s:
    s = s.replace(o, n, 1)
    print("OK")
else:
    print("MISS")
io.open(p, "w", encoding="utf-8", newline="").write(s)
