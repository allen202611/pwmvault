import io

# 1) 修 screen_lock 的导入
p = r"D:\PwmVault\repo\app\screen_lock.py"
s = io.open(p, encoding="utf-8").read()
nl = "\r\n" if "\r\n" in s else "\n"
o = "    C_GLOW,\n    C_OK,".replace("\n", nl)
n = "    C_GLOW,\n    C_GLOW_RED,\n    C_OK,".replace("\n", nl)
if o in s and "C_GLOW_RED," not in s:
    s = s.replace(o, n, 1)
    print("OK-import")
else:
    print("SKIP-import")
io.open(p, "w", encoding="utf-8", newline="").write(s)

# 2) 测试排除 docstring 与行尾注释
p = r"D:\PwmVault\repo\tests_ui\test_theme_names.py"
s = io.open(p, encoding="utf-8").read()


def strip(src: str) -> str:
    """去掉三引号块和行尾注释，只留真代码。"""
    src = re.sub(r'"""[\s\S]*?"""', "", src)
    src = re.sub(r"'''[\s\S]*?'''", "", src)
    out = []
    for line in src.splitlines():
        i = line.find("#")
        out.append(line[:i] if i >= 0 else line)
    return "\n".join(out)


s = s.replace("import io\nimport os\nimport re\nimport sys",
              "import io\nimport os\nimport re\nimport sys")
s = s.replace('    src = io.open(os.path.join(APP, fn), encoding="utf-8").read()\n    # 只看真正当作名字用的',
              '    src = strip(io.open(os.path.join(APP, fn), encoding="utf-8").read())\n    # 只看真正当作名字用的')
s = s.replace('        src = io.open(os.path.join(APP, fn), encoding="utf-8").read()\n        if re.search',
              '        src = strip(io.open(os.path.join(APP, fn), encoding="utf-8").read())\n        if re.search')
s = s.replace('OK, FAIL = [], []', '''def strip(src: str) -> str:
    """去掉三引号块和行尾注释，只留真代码 —— 文档里提一嘴不算使用。"""
    src = re.sub(r'"""[\\s\\S]*?"""', "", src)
    src = re.sub(r"'''[\\s\\S]*?'''", "", src)
    out = []
    for line in src.splitlines():
        i = line.find("#")
        out.append(line[:i] if i >= 0 else line)
    return "\\n".join(out)


OK, FAIL = [], []''')
io.open(p, "w", encoding="utf-8", newline="").write(s)
print("patched test")
