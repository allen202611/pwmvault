# -*- coding: utf-8 -*-
"""验证打包版的路径逻辑（便携 / 常规），不需要真开窗口。"""
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys

ROOT = _ROOT
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import main  # noqa: E402

print("源码态 app_dir =", main.app_dir())
print("源码态 vault   =", main.real_vault_path())

# 假装是打包后的 exe（临时建出目录，结束时清掉，避免污染仓库）
exe_dir = os.path.join(ROOT, "dist", "PwmVault")
os.makedirs(exe_dir, exist_ok=True)
sys.frozen = True
sys.executable = os.path.join(exe_dir, "PwmVault.exe")
print("打包态 app_dir =", main.app_dir())
print("打包态 vault   =", main.real_vault_path())
assert main.app_dir() == exe_dir, main.app_dir()
assert main.real_vault_path().lower().endswith("pwmvault\\vault.pvault"), main.real_vault_path()

# 便携：exe 旁边放 portable.txt
mark = os.path.join(exe_dir, "portable.txt")
open(mark, "w", encoding="utf-8").close()
try:
    home = main.portable_home()
    p = main.real_vault_path()
    print("便携 home      =", home)
    print("便携 vault     =", p)
    assert home == os.path.join(exe_dir, "data"), home
    assert p == os.path.join(exe_dir, "data", "vault.pvault"), p
finally:
    os.remove(mark)
    for d in (exe_dir, os.path.dirname(exe_dir)):
        try:
            os.rmdir(d)          # 只在目录为空时成功，残留文件就留着不硬删
        except OSError:
            pass
print("全部通过")
