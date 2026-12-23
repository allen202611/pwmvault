import io

p = r"D:\PwmVault\repo\app\main.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"

def rep(tag, old, new):
    global s
    o, n = old.replace("\n", nl), new.replace("\n", nl)
    if o in s:
        s = s.replace(o, n, 1)
        print("OK-" + tag)
    else:
        print("MISS-" + tag)

rep("arg",
    """    if "--search" in argv:""",
    """    if "--reveal" in argv:
        def _do_reveal() -> None:
            win._list._sel_key = ("item", 0, 0)
            eid = win._list._entry_id(win._list._sel_key)
            if eid:
                win._reveal_entry(eid)
        QTimer.singleShot(1800, _do_reveal)
    if "--search" in argv:""")

io.open(p, "w", encoding="utf-8", newline="").write(s)
print("written")
