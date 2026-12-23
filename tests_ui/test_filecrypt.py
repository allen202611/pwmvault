"""文件加密容器模块 + FileCryptoPanel 的离屏集成测试。

覆盖：
    1  1KB / 3MB 随机字节往返，内容与 sha256 一致
    2  错密码被拒，原因含「密码」
    3  篡改密文被 AEAD 拒绝
    4  AAD 混用（b"pwm-v2"）解不开本模块容器（证明 AAD 绑对了）
    5  文件级：encrypt_file → .pvault 容器、原件保留；decrypt_file 还原一致
    6  目标重名自动加 ` (2)`，不覆盖
    7  容器 JSON 里不含明文片段
    8  面板回调接线：verify 不通过不产生容器；stub 回收站走「先加密再隐藏」并发审计
    9  hit() 命中键 / 行；右键菜单 4 项
   10  lang_en_filecrypt.EN 覆盖面板固定中文

用法（离屏）：
    $env:QT_QPA_PLATFORM='offscreen'; python tests_ui\\test_filecrypt.py
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

import filecrypt  # noqa: E402
from screen_files import FileCryptoPanel, MENU_ITEMS  # noqa: E402
import lang_en_filecrypt  # noqa: E402

fails: list[str] = []
count = 0


def chk(name: str, cond: bool, extra: str = "") -> None:
    global count
    count += 1
    if cond:
        print(f"  ok   {name}")
    else:
        fails.append(name)
        print(f"  FAIL {name} {extra}")


rnd = random.Random(20261222)

# ===================== 1 字节级往返：1KB / 3MB ==============================
data1 = bytes(rnd.randrange(256) for _ in range(1024))
doc1 = filecrypt.encrypt_bytes(data1, "pw-1kb", "note.bin")
plain1, err1 = filecrypt.decrypt_bytes(doc1, "pw-1kb")
chk("1KB 往返内容一致", plain1 == data1, err1)
chk("1KB 容器 sha256 与明文一致",
    hashlib.sha256(data1).hexdigest() == doc1["sha256"], doc1.get("sha256"))

data3 = bytes(rnd.randrange(256) for _ in range(3 * 1024 * 1024))
t0 = time.perf_counter()
doc3 = filecrypt.encrypt_bytes(data3, "pw-3mb", "big.bin")
enc_ms = (time.perf_counter() - t0) * 1000
t0 = time.perf_counter()
plain3, err3 = filecrypt.decrypt_bytes(doc3, "pw-3mb")
dec_ms = (time.perf_counter() - t0) * 1000
chk("3MB 往返内容一致", plain3 == data3, err3)
chk("3MB 容器 sha256 与明文一致",
    hashlib.sha256(data3).hexdigest() == doc3["sha256"], doc3.get("sha256"))
print(f"  3MB 加密 {enc_ms:.1f} ms · 解密 {dec_ms:.1f} ms")

# ===================== 2 错密码 ==========================================
plain, err = filecrypt.decrypt_bytes(doc1, "wrong-pass-2026")
chk("错密码被拒", plain is None and "密码" in err, err)

# ===================== 3 篡改密文 =========================================
bad = json.loads(json.dumps(doc1))
ct = bad["ct"]
flip = "A" if ct[10] != "A" else "B"
bad["ct"] = ct[:10] + flip + ct[11:]
plain, err = filecrypt.decrypt_bytes(bad, "pw-1kb")
chk("篡改密文被 AEAD 拒绝", plain is None and "损坏" in err, err)

# ===================== 4 AAD 混用必须失败 =================================
from cryptography.exceptions import InvalidTag  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402
from argon2.low_level import Type, hash_secret_raw  # noqa: E402

salt = filecrypt._b64d(doc1["kdf"]["salt"])
key = hash_secret_raw(
    secret="pw-1kb".encode("utf-8"), salt=salt,
    time_cost=3, memory_cost=65536, parallelism=1,
    hash_len=32, type=Type.ID,
)
aad_mix = False
try:
    # 故意拿库信封的 AAD 去解文件容器：标签必校验失败
    AESGCM(key).decrypt(filecrypt._b64d(doc1["iv"]), filecrypt._b64d(doc1["ct"]),
                        b"pwm-v2")
except InvalidTag:
    aad_mix = True
chk("AAD 混用（pwm-v2）解密失败", aad_mix)

# ===================== 5 文件级往返 =======================================
tmp = tempfile.mkdtemp(prefix="pwm-file-test-")
src = os.path.join(tmp, "原文件.pdf")
payload = rnd.randbytes(4096)
with open(src, "wb") as fh:
    fh.write(payload)

ok, msg, dst = filecrypt.encrypt_file(src, "file-pw")
chk("文件级加密成功", ok and dst.endswith(".pvault"), msg)
chk("产物是 .pvault 容器", filecrypt.is_container(dst))
chk("原文件还在", os.path.isfile(src))

ok2, msg2, restored = filecrypt.decrypt_file(dst, "file-pw")
chk("文件级解密成功", ok2, msg2)
chk("还原内容与原件一致", open(restored, "rb").read() == payload)

# ===================== 6 重名自动加 (2) ==================================
ok3, msg3, dst2 = filecrypt.encrypt_file(src, "file-pw")
chk("重名加密自动加 (2)",
    os.path.basename(dst2) == "原文件 (2).pdf.pvault", dst2)
ok4, msg4, rst2 = filecrypt.decrypt_file(dst, "file-pw")
import re as _re
_bumped = bool(_re.fullmatch(r"原文件 \(\d+\)\.pdf", os.path.basename(rst2)))
chk("重名解密自动递增序号", _bumped, rst2)
chk("再次还原内容仍一致", open(rst2, "rb").read() == payload)

# ===================== 7 容器内不含明文 ====================================
marker = "MARKER-ALPHA-2026-xyz-7f3a"
m_src = os.path.join(tmp, "标记.txt")
with open(m_src, "w", encoding="utf-8") as fh:
    fh.write(marker)
ok5, msg5, m_dst = filecrypt.encrypt_file(m_src, "file-pw")
chk("标记文件加密成功", ok5, msg5)
raw = open(m_dst, "rb").read()
chk("容器 JSON 不含明文标记串", marker.encode("utf-8") not in raw)

# ===================== 8 面板回调接线 =====================================
panel = FileCryptoPanel()
panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
panel.set_dir(tmp)
panel.refresh()

# 8a verify 不通过：不产生任何 .pvault
panel.set_verify(lambda pw: False)
panel._pwd.setText("file-pw")
before = {n for n in os.listdir(tmp) if n.endswith(".pvault")}
names = [f["name"] for f in panel._files]
chk("面板列出目录文件", len(names) >= 3, str(names))
panel._sel = names.index("原文件.pdf")
panel._encrypt_selected()
after = {n for n in os.listdir(tmp) if n.endswith(".pvault")}
chk("verify 不通过不产生容器", after == before, f"新增={after - before}")
chk("verify 失败提示密码不对", "密码不对" in panel._msg, panel._msg)

# 8b stub 回收站：先加密再隐藏，发出审计
audited: list[str] = []
panel.audited.connect(lambda s: audited.append(s))
panel.set_trash_fn(lambda p: (True, "stub"))
panel._sel = names.index("原文件.pdf")
panel._hide_selected()
chk("隐藏原件发出审计文案", len(audited) == 1 and "原文件.pdf" in audited[0],
    str(audited))

# 8c 没有同名容器时拒绝隐藏
plain_only = os.path.join(tmp, "无容器.docx")
with open(plain_only, "wb") as fh:
    fh.write(b"hello only")
panel.refresh()
names = [f["name"] for f in panel._files]
panel._sel = names.index("无容器.docx")
panel._hide_selected()
chk("无容器时拒绝隐藏", "先加密" in panel._msg, panel._msg)

# 8d 用当前库密码信号
master_fired = []
panel.use_master.connect(lambda: master_fired.append(1))
panel._activate("master")
chk("用当前库密码发出 use_master 信号", len(master_fired) == 1)

# ===================== 9 hit() / 菜单行数 ==================================
chk("右键菜单 4 项", len(MENU_ITEMS) == 4, str(MENU_ITEMS))
chk("hit 命中加密键", panel.hit(panel._geo["encrypt"].center()) == "encrypt")
chk("hit 命中解密键", panel.hit(panel._geo["decrypt"].center()) == "decrypt")
chk("hit 命中返回键", panel.hit(panel._geo["back"].center()) == "back")
chk("hit 命中文件行", panel.hit(panel._row_rect(0).center()) == "row")

# 菜单打开后命中菜单项
panel._menu_row = panel._sel
chk("菜单打开后命中菜单项",
    panel.hit(panel._menu_item_rect(0).center()) == "menu:0")

# ===================== 10 EN 覆盖固定中文 ==================================
drawn = [
    "文件加密",
    "加密成 .pvault 容器，AAD 绑定 pwm-v2-file；候选目录里的文件不上传、不联网",
    "加密", "解密", "返回", "用当前库密码", "密码", "输入密码",
    "加密成 .pvault", "解密 .pvault", "隐藏原件（进回收站）",
    "在资源管理器打开所在文件夹", "密码不对", "先加密，再隐藏原件",
    "请先在列表里选一个文件", "这个目录里没有文件",
]
missing = [s for s in drawn if s not in lang_en_filecrypt.EN]
chk("EN 覆盖面板固定中文", not missing, str(missing))

# --------------------------------------------------------------------------
print(f"\n通过 {count - len(fails)} 项，失败 {len(fails)}")
if fails:
    print("失败项：" + "、".join(fails))
    sys.exit(1)
