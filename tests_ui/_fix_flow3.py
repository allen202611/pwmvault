# -*- coding: utf-8 -*-
"""坑：密码本没有系统标题栏，(680,12) 正是「已解锁→锁定」键，一点就把自己锁了。
改成点列表中部空白处来激活窗口。"""
import io

p = r"D:\PwmVault\repo\tests_ui\flow_menu.py"
s = io.open(p, encoding="utf-8").read()

s = s.replace('click(680, 12, wait=0.35)             # 先点标题栏空白，把窗口真点到前台',
              'click(380, 700, wait=0.3)             # 点列表中部空白激活窗口（别点右上角，那是锁定键）\n'
              'click(380, 700, wait=0.35)            # 第一下只激活，第二下才真点到控件')

io.open(p, "w", encoding="utf-8", newline="\n").write(s)
print("patched")
