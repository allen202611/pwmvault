import io

p = r"D:\PwmVault\repo\docs\S1交付说明.md"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"


def rep(t, o, n):
    global s
    o, n = o.replace("\n", nl), n.replace("\n", nl)
    if o in s:
        s = s.replace(o, n, 1)
        print("OK-" + t)
    else:
        print("MISS-" + t)


rep("table",
    '''| 立刻备份 | `Ctrl+B`：马上存一次，顺带留一份历史，底栏提示「已备份（共 N 份历史）」 |''',
    '''| 立刻备份 | `Ctrl+B`：马上存一次，顺带留一份历史，底栏提示「已备份（共 N 份历史）」 |
| 收藏 | 选中条目按 `Ctrl+D`，行尾出现琥珀 ★；折叠着的站点行也会挂星，一眼知道哪组里有收藏 |
| 只看收藏 | `Ctrl+Shift+D`：列表只留收藏的条目，搜索框右侧读数变琥珀「★ 02」；再按一次看全部 |
| 全部展开 / 折叠 | `Ctrl+E` |''')

rep("keys",
    '''| `Ctrl+B` | 立刻备份一次 |''',
    '''| `Ctrl+B` | 立刻备份一次 |
| `Ctrl+D` / `Ctrl+Shift+D` | 收藏选中条目 / 只看收藏 |
| `Ctrl+E` | 全部展开或全部折叠 |''')

io.open(p, "w", encoding="utf-8", newline="").write(s)
