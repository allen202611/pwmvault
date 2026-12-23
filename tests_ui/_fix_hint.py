import io

p = r"D:\PwmVault\repo\app\screen_list.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"
old = '''                   "方向键选择  ·  Enter 复制密码  ·  Esc 返回")'''
new = '''                   "↑↓ 选择  ·  Enter 复制密码  ·  Ctrl+Shift+C 账号  ·  Ctrl+B 备份  ·  Esc 返回")'''
old = old.replace("\n", nl)
new = new.replace("\n", nl)
if old in s:
    s = s.replace(old, new, 1)
    print("OK-hint")
else:
    print("MISS-hint")
io.open(p, "w", encoding="utf-8", newline="").write(s)
