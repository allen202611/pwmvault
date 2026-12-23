# -*- coding: utf-8 -*-
"""把 flow_menu.py 改成真敲主密码进列表（--unlock 在真窗口里没生效，改用真实输入路径）。"""
import io

p = r"D:\PwmVault\repo\tests_ui\flow_menu.py"
s = io.open(p, encoding="utf-8").read()

s = s.replace('[pyw, APP, "--pos", "-830,0", "--top", "--demo", "--unlock", "demo123"]',
              '[pyw, APP, "--pos", "-830,0", "--top", "--demo"]')

helper = '''

def type_text(text, gap=0.06):
    """逐字打进去（全小写字母+数字，不涉及 shift）。"""
    focus()
    time.sleep(0.1)
    for ch in text:
        vk = user32.VkKeyScanW(ord(ch)) & 0xFF
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.02)
        user32.keybd_event(vk, 0, 2, 0)
        time.sleep(gap)

'''
s = s.replace('\n\ndef esc(wait=0.7):', helper + '\ndef esc(wait=0.7):')

s = s.replace('shot("v140_flow_list.png")\nclick(680, 12, wait=0.35)',
              'shot("v140_flow_lock.png")\n\n'
              '# 真敲主密码：点输入槽 → 打字 → 点解锁\n'
              'click(380, 454, wait=0.6)\n'
              'type_text("demo123")\n'
              'time.sleep(0.3)\n'
              'click(380, 838, wait=1.6)\n'
              'shot("v140_flow_list.png")\n'
              'click(680, 12, wait=0.35)')

io.open(p, "w", encoding="utf-8", newline="\n").write(s)
print("patched")
