"""CSV 导入：Chrome / Bitwarden / 1Password / LastPass / KeePassXC 五种表头 + 去重 + 编码。

用法（tests_ui 下）：python test_csv_import.py
不依赖 Qt，纯逻辑，几秒跑完。
"""
from __future__ import annotations

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

import importer  # noqa: E402
from pwm.vault import Vault  # noqa: E402

TMP = tempfile.mkdtemp(prefix="pwm-csv-")
OK = []


def check(name, cond, extra=""):
    print(("  [ ok] " if cond else "  [FAIL] ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        raise SystemExit(f"失败：{name}")


def write(name, text, encoding="utf-8"):
    p = os.path.join(TMP, name)
    with open(p, "w", encoding=encoding, newline="") as fh:
        fh.write(text)
    return p


CHROME = (
    "name,url,username,password,note\n"
    "GitHub,https://github.com/,me@example.com,Pw1!aaaa,常用\n"
    "GitHub,https://github.com/,other@example.com,Pw1!bbbb,\n"
    "淘宝,https://www.taobao.com/login,13800000000,Tb2@cccc,\n"
    ",,,\n"                       # 空行，要忽略
    "坏行,,,,,\n"                  # 只有名字，算 bad
)

BITWARDEN = (
    "folder,favorite,type,name,notes,fields,reprompt,login_uri,login_username,login_password,login_totp\n"
    "工作,1,login,银行,工资卡,,0,https://bank.example.com/,user1,Bank3#dddd,otpauth://totp/Bank?secret=JBSWY3DPEHPK3PXP\n"
)

ONE_PASS = (
    "Title,Url,Username,Password,OTPAuth,Notes\n"
    "邮箱,https://mail.example.com,me@example.com,Mail4$eeee,,备注\n"
)

LASTPASS = (
    "url,username,password,extra,name,grouping,fav\n"
    "https://forum.example.com,forumuser,Forum5%ffff,,论坛,社区,0\n"
)

KEEPASS = (
    "Account,Login Name,Password,Web Site,Comments\n"
    "云盘,clouduser,Cloud6^gggg,https://cloud.example.com,家庭\n"
)

print("\n[1 认表头：五家都能读，行数对]")
for label, text, want in (("Chrome", CHROME, 3), ("Bitwarden", BITWARDEN, 1),
                          ("1Password", ONE_PASS, 1), ("LastPass", LASTPASS, 1),
                          ("KeePassXC", KEEPASS, 1)):
    p = write(f"{label}.csv", text)
    items, stats = importer.read_rows(p)
    check(f"{label} 解析出 {want} 条", len(items) == want, f"实得 {len(items)} stats={stats}")

print("\n[2 Chrome 的坏行算 bad，空行不算]")
items, stats = importer.read_rows(write("c2.csv", CHROME))
check("bad = 1", stats["bad"] == 1, f"stats={stats}")
check("空行没被算进 rows", stats["rows"] == 4, f"stats={stats}")

print("\n[3 GBK 编码（Excel 另存）也能读]")
g = write("gbk.csv", CHROME, encoding="gb18030")
items, _ = importer.read_rows(g)
check("GBK 读出 3 条且中文没乱码", len(items) == 3 and items[0]["title"] == "GitHub", items[0]["title"])

print("\n[4 host 归一]")
check("去 scheme/www/路径", importer.host_of("https://www.taobao.com/login?x=1") == "taobao.com",
      importer.host_of("https://www.taobao.com/login?x=1"))
check("空 url → 空", importer.host_of("") == "")
check("带端口", importer.host_of("http://127.0.0.1:8080/a") == "127.0.0.1")

print("\n[5 真并进库：同站同账号跳过，其余新增]")
v = Vault(os.path.join(TMP, "v.pvault"))
v.create("master-pw")
v.upsert({"id": "old1", "title": "GitHub", "template": "login",
          "url": "https://github.com/login", "account": "me@example.com",
          "password": "OLDPASS", "totp": "", "notes": "", "history": [],
          "createdAt": "2026-01-01T00:00:00+08:00", "updatedAt": "2026-01-01T00:00:00+08:00"})
st = importer.merge_into(v, write("m.csv", CHROME))
check("新增 2 条（other@github / 淘宝）", st["added"] == 2, f"stats={st}")
check("跳过 1 条（同站同账号）", st["skipped"] == 1, f"stats={st}")
check("老条目的密码没被覆盖",
      (v.get("old1") or {}).get("password") == "OLDPASS",
      (v.get("old1") or {}).get("password"))
check("库里现在 3 条", len(v.entries()) == 3, len(v.entries()))
check("导入的字段名照 pwm-v2（有 template/history/updatedAt）",
      all(k in (v.entries()[0]) for k in ("template", "history", "updatedAt")))

print("\n[6 再导一次：一条都不新增（幂等）]")
st2 = importer.merge_into(v, write("m2.csv", CHROME))
check("added = 0", st2["added"] == 0, f"stats={st2}")
check("skipped = 3", st2["skipped"] == 3, f"stats={st2}")

print("\n[7 Bitwarden 的 otpauth:// 原样存进 totp]")
st3 = importer.merge_into(v, write("bw.csv", BITWARDEN))
check("新增 1 条", st3["added"] == 1, f"stats={st3}")
totp = next(e for e in v.entries() if e["title"] == "银行")["totp"]
check("totp 保留了 otpauth 链接", totp.startswith("otpauth://"), totp[:30])

print("\n[8 不像密码本导出的文件要给人话]")
p = write("bad.csv", "foo,bar\n1,2\n")
try:
    importer.read_rows(p)
    check("该报错却没报", False)
except ValueError as exc:
    check("报错是人话", "CSV" in str(exc), str(exc))
try:
    importer.read_rows(write("empty.csv", ""))
    check("空文件该报错却没报", False)
except ValueError as exc:
    check("空文件报错是人话", "空" in str(exc), str(exc))

print("\n全部通过")
import shutil  # noqa: E402

shutil.rmtree(TMP, ignore_errors=True)
