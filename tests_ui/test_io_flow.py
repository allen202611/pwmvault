"""S4 存放与备份链路的离屏集成测试：走真实代码路径，不靠鼠标。

覆盖：
    1  导出 = 复制加密信封原件（字节一致、无明文、能被同一个主密码解开）
    2  导入 = 用另一个库、另一个主密码打开后合并（同 id 取新 / 重复跳过 / 删除不搬）
    3  错主密码被拒，且本地库一个字节不动、仍可继续用
    4  指向自己的库 / 垃圾文件 被拒，文案是人话
    5  合并结果落盘，重开库条目数一致
    6  信封格式一个字节没变（字段集合 + AAD）
    7  审计留痕
    8  全部跳过时不无谓重写库文件
    9  三个态的离屏外观截图（只截图，不占屏幕）

用法：python tests_ui\test_io_flow.py
"""

import copy
import hashlib
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))
sys.path.insert(0, os.path.join(_ROOT, "PwmVault"))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication([])

from pwm import format as fmt  # noqa: E402
from pwm.vault import Vault  # noqa: E402

import demo_lib  # noqa: E402
from screen_io import (  # noqa: E402
    IOPanel,
    TransferError,
    export_copy,
    import_merge,
    merge_entries,
    read_envelope_info,
)
import screen_io  # noqa: E402

SHOTS = os.path.join(_ROOT, "shots")


def sha(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def stamp(path: str) -> tuple:
    st = os.stat(path)
    return (st.st_size, int(st.st_mtime), sha(path))


tmpdir = tempfile.mkdtemp(prefix="pwm-io-test-")
local_path = os.path.join(tmpdir, "vault.pvault")
foreign_path = os.path.join(tmpdir, "对方的库.pvault")
local_master = "demo123"
foreign_master = "other-pass-2026"

# ---- 本地库：真建一个，灌和演示库同一套条目 ----------------------------------
now = fmt.now_iso()
seeds = demo_lib.seed_entries(now)
v = Vault(local_path)
v.create(local_master)
for item in seeds:
    v.upsert(item)
local_before = {e["id"]: copy.deepcopy(e) for e in v.entries()}
print(f"起点：本地 {len(local_before)} 条，回收站 {len(v.data.get('trash') or [])} 条")

# ---- 对方的库：另一个主密码，内容刻意和本地交叉 ------------------------------
w0, w1, w2, w3 = seeds[0], seeds[1], seeds[2], seeds[3]

incoming = [
    # 同 id、对方更新 → 覆盖
    dict(copy.deepcopy(w0), account="138****9999", updatedAt="2027-01-01T00:00:00+08:00"),
    # 同 id、对方更旧（时区写法还不一样）→ 跳过
    dict(copy.deepcopy(w1), account="old@example.com", updatedAt="2020-01-01T00:00:00+00:00"),
    # 不同 id、同标题 + 同一目标（写法不同）→ 判重跳过
    {"id": "dup000000001", "title": w2["title"], "template": "login",
     "account": "dup@corp.com", "password": "x", "url": "https://github.com/",
     "targets": [{"type": "domain", "value": "HTTPS://GitHub.com:443/"}],
     "notes": "", "tags": [], "fields": [], "excludes": [], "history": [],
     "createdAt": now, "updatedAt": now, "deletedAt": None, "totp": "",
     "expiresAt": "", "fav": False},
    # 全新的条目 → 新增
    {"id": "brand0000001", "title": "Tailscale", "template": "login",
     "account": "me@ts.net", "password": "Ts!2026#kq", "url": "https://login.tailscale.com",
     "targets": [{"type": "domain", "value": "tailscale.com"}],
     "notes": "", "tags": [], "fields": [], "excludes": [], "history": [],
     "createdAt": now, "updatedAt": now, "deletedAt": None, "totp": "",
     "expiresAt": "", "fav": False},
    # 对方的删除记录 → 不搬
    dict(copy.deepcopy(w0), id="deleted00001", title="已废弃的站点",
         deletedAt="2026-12-01T10:00:00+08:00", updatedAt="2026-12-01T10:00:00+08:00"),
    # 同 id、对方更新但同时标了删除 → 不能借导入删掉本地条目
    dict(copy.deepcopy(w3), updatedAt="2027-02-02T00:00:00+08:00",
         deletedAt="2027-02-02T00:00:00+08:00"),
    # 不同 id、同标题 + 同目标但大小写不同 → 判重跳过
    {"id": "dup000000002", "title": "微信", "template": "app",
     "account": "wx2", "password": "y", "url": "",
     "targets": [{"type": "exe", "value": "wechat.exe"}],
     "notes": "", "tags": [], "fields": [], "excludes": [], "history": [],
     "createdAt": now, "updatedAt": now, "deletedAt": None, "totp": "",
     "expiresAt": "", "fav": False},
]
EXPECT = {"added": 1, "updated": 1, "skipped": 5, "total": 7}

foreign = Vault(foreign_path)
foreign.create(foreign_master)
for item in incoming:
    foreign.upsert(item)
foreign.lock()
print(f"对方库：{foreign_path}（主密码 {foreign_master}，和本地不是一个）")

panel = IOPanel(v)
panel.setAttribute(screen_io.Qt.WidgetAttribute.WA_DontShowOnScreen, True)
fired = {"exported": [], "imported": [], "closed": 0}
panel.exported.connect(lambda path: fired["exported"].append(path))
panel.imported.connect(lambda stats: fired["imported"].append(dict(stats)))
panel.closed.connect(lambda: fired.__setitem__("closed", fired["closed"] + 1))
panel.open_menu()
panel.show()
app.processEvents()

# ===================== 1 导出 ==============================
export_path = os.path.join(tmpdir, "导出", f"密码保险柜备份_{fmt.now_iso()[:10]}.pvault")
out = panel.export_to(export_path)
assert out and os.path.exists(out), "导出没生成文件"
assert sha(out) == sha(local_path), "导出的不是信封原件的字节拷贝"
raw = open(out, "rb").read()
for secret in (w0["password"], w0["account"], w1["password"], "Wx@2024#7fLq"):
    assert secret.encode("utf-8") not in raw, f"导出文件里出现了明文：{secret}"
again = Vault(out)
again.load()
again.unlock(local_master)
assert len(again.entries()) == len(local_before), "导出的库解不开或条数不对"
assert fired["exported"] and fired["exported"][-1] == out, "exported 信号没发"
assert any(a.get("kind") == "export" for a in v.data.get("audit") or []), "没记导出审计"
print(f"1 导出：sha256 {sha(out)[:8]} 与源库一致 · 无明文 · 同密码可解 {len(again.entries())} 条 · 已记审计")

# ===================== 2 错主密码 ==========================
disk_before = stamp(local_path)
state_before = copy.deepcopy(v.data["entries"])
res = panel.stage_import(foreign_path)
assert res["ok"] and res["name"].endswith(".pvault"), res
bad = panel.confirm_import("wrong-password")
assert not bad.get("ok"), "错主密码居然合并成功了"
assert "主密码" in (bad.get("error") or ""), f"错密码的报错不通人话：{bad}"
assert v.data["entries"] == state_before, "错主密码也动了内存里的条目"
assert stamp(local_path) == disk_before, "错主密码改写了磁盘上的库"
assert v.unlocked, "错主密码之后库被弄成锁定了"
print(f"2 错主密码：被拒（{bad['error']}）· 磁盘未变 · 库仍解锁")

# ===================== 3 真导入 ============================
stats = panel.confirm_import(foreign_master)
assert stats.get("ok"), f"导入失败：{stats}"
for key, want in EXPECT.items():
    assert stats[key] == want, f"统计项 {key} 应为 {want}，实测 {stats[key]}（{stats}）"
assert fired["imported"] and fired["imported"][-1]["added"] == EXPECT["added"], "imported 信号不对"

by_id = {e["id"]: e for e in v.entries()}
assert by_id[w0["id"]]["account"] == "138****9999", "同 id 更新没生效"
assert by_id[w1["id"]]["account"] == local_before[w1["id"]]["account"], "更旧的同 id 条目被盖了"
assert not by_id[w3["id"]].get("deletedAt"), "对方的删除标记把本地条目删了"
assert any(e["title"] == "Tailscale" for e in v.entries()), "新增条目没进来"
assert not any(e["title"] == "已废弃的站点" for e in v.entries()), "对方的删除记录被搬进来了"
assert len(v.entries()) == len(local_before) + EXPECT["added"], "条目数不对"
print(f"3 合并：新增 {stats['added']} · 更新 {stats['updated']} · 跳过 {stats['skipped']}"
      f" · 条目 {len(local_before)} → {len(v.entries())}")

# ===================== 4 合并结果落盘 ======================
disk = Vault(local_path)
disk.load()
disk.unlock(local_master)
disk_entries = {e["id"]: e for e in disk.entries()}
assert len(disk_entries) == len(v.entries()), "落盘后条数不一致"
assert disk_entries[w0["id"]]["account"] == "138****9999", "落盘后更新丢了"
env = fmt.read_file(local_path)
# 六个必需键名字/语义/取值口径不动；顶层可带可选字段（recovery / vaultId）
assert {"app", "v", "kdf", "iv", "ct", "savedAt"} <= set(env), f"信封缺必需键：{sorted(env)}"
assert set(env["kdf"]) == {"name", "m", "t", "p", "salt"}, f"kdf 字段变了：{sorted(env['kdf'])}"
assert env["kdf"]["name"] == "argon2id" and int(env["v"]) == 2, "pwm-v2 口径变了"
assert fmt.AAD == b"pwm-v2", "AAD 被改了"
print(f"4 落盘：重开读到 {len(disk_entries)} 条 · 信封字段 {sorted(env)} · AAD 未动")

# ===================== 5 审计 ==============================
kinds = [a.get("kind") for a in v.data.get("audit") or []]
assert "import" in kinds and "export" in kinds, f"审计里没有 export/import：{kinds[-6:]}"
last = [a for a in v.data["audit"] if a.get("kind") == "import"][-1]
assert "138" not in (last.get("detail") or ""), "审计明细里带了内容"
print(f"5 审计：{last['kind']} → {last['target']} · {last['detail']}")

# ===================== 6 重复导同一份：全跳过 ==============
before = stamp(local_path)
again_stats = import_merge(v, foreign_path, foreign_master)
assert again_stats["added"] == 0 and again_stats["updated"] == 0, f"重复导入又加东西了：{again_stats}"
assert stamp(local_path) == before, "全部跳过时仍然重写了库文件"
print(f"6 重复导入：新增 0 / 更新 0 / 跳过 {again_stats['skipped']} · 库文件未被重写")

# ===================== 7 拒收：自己的库 / 垃圾文件 ==========
try:
    read_envelope_info(local_path)
    self_import = True
except TransferError as exc:
    self_import = str(exc)
bad_self = panel.stage_import(local_path)
assert not bad_self["ok"], "指向自己的库居然通过了"
assert "当前这个库" in bad_self["error"], bad_self["error"]

junk = {
    "不是json": "这不是 JSON",
    "app 不对": '{"app":"other","v":2,"ct":"x","iv":"y","kdf":{"name":"argon2id","salt":"z"}}',
    "版本不对": '{"app":"pwm","v":1,"ct":"x","iv":"y","kdf":{"name":"argon2id","salt":"z"}}',
    "没有密文": '{"app":"pwm","v":2,"iv":"y","kdf":{"name":"argon2id","salt":"z"}}',
    # 下面两条是独立校验抓到的漏网口子：缺 iv / kdf 参数不全曾抛裸 KeyError
    "缺 iv": ('{"app":"pwm","v":2,"ct":"x","kdf":{"name":"argon2id","m":65536,'
              '"t":3,"p":1,"salt":"z"}}'),
    "kdf 缺参数": ('{"app":"pwm","v":2,"iv":"y","ct":"x","kdf":{"name":"argon2id",'
                   '"salt":"z"}}'),
}
for label, body in junk.items():
    path = os.path.join(tmpdir, f"junk-{abs(hash(label))}.pvault")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(body)
    try:
        read_envelope_info(path)
    except TransferError as exc:
        assert str(exc) and not str(exc).startswith("Traceback"), f"{label} 的报错不通人话"
    except Exception as exc:                     # 裸 KeyError/TypeError 一律算没拦住
        raise AssertionError(f"{label} 抛了非 TransferError：{type(exc).__name__}: {exc}")
    else:
        raise AssertionError(f"{label} 应该被拒收")
    # 从 import_merge 这条真入口再走一遍，确认拦的是人话而不是裸异常
    try:
        import_merge(v, path, "whatever")
    except TransferError:
        pass
    except Exception as exc:
        raise AssertionError(f"{label} 走 import_merge 抛了 {type(exc).__name__}: {exc}")
    else:
        raise AssertionError(f"{label} 走 import_merge 居然合并了")
print(f"7 拒收：自己的库「{bad_self['error']}」· {len(junk)} 种畸形信封各自给出人话")

# ===================== 8 三个态的离屏外观 ==================
# 再备一份"对方库"，让完成态截图里的数字不是 0
shot_path = os.path.join(tmpdir, "拍照用的对方库.pvault")
shot_vault = Vault(shot_path)
shot_vault.create("shot-pass")
for extra in (
    {"id": "shot00000001", "title": "Figma", "template": "login",
     "account": "design@studio.io", "password": "Fg!8kQz2", "url": "https://figma.com",
     "targets": [{"type": "domain", "value": "figma.com"}],
     "notes": "", "tags": [], "fields": [], "excludes": [], "history": [],
     "createdAt": now, "updatedAt": now, "deletedAt": None, "totp": "",
     "expiresAt": "", "fav": False},
    {"id": "shot00000002", "title": "Cloudflare", "template": "login",
     "account": "ops@studio.io", "password": "Cf#7mLp3", "url": "https://dash.cloudflare.com",
     "targets": [{"type": "domain", "value": "cloudflare.com"}],
     "notes": "", "tags": [], "fields": [], "excludes": [], "history": [],
     "createdAt": now, "updatedAt": now, "deletedAt": None, "totp": "",
     "expiresAt": "", "fav": False},
    dict(copy.deepcopy(w1), id="shot00000003", title="GitHub", account="dup@x.com",
         updatedAt="2020-01-01T00:00:00+08:00"),
):
    shot_vault.upsert(extra)
shot_vault.lock()

os.makedirs(SHOTS, exist_ok=True)
# 离屏平台没有系统字库，不注册就是一堆豆腐块——先按文件注册微软雅黑/Consolas
print(f"字体：注册 {screen_io.load_system_fonts()} 个字体族（离屏平台默认是 0）")
panel.open_menu()
app.processEvents()
shots = []
for tag, prep in (
    ("menu", lambda: panel.open_menu()),
    ("import", lambda: panel.stage_import(shot_path)),
    ("done", lambda: panel.confirm_import("shot-pass")),
):
    prep()
    app.processEvents()
    pix = panel.grab()
    path = os.path.join(SHOTS, f"v80_io_{tag}.png")
    ok = pix.save(path, "PNG")
    assert ok and pix.width() == 760 and pix.height() == 1340, f"{tag} 截图失败"
    shots.append((tag, path, pix))
print("8 外观：" + " · ".join(f"{t} {os.path.basename(p)}" for t, p, _ in shots))

# 三张图不能完全一样（说明确实换了态）
h = {t: sha(p) for t, p, _ in shots}
assert len(set(h.values())) == 3, f"三个态的截图长得一样：{h}"
print("   三态画面互不相同：" + " · ".join(f"{t}={v[:6]}" for t, v in h.items()))

# ===================== 9 merge_entries 的纯函数行为 =========
existing = [{"id": "a", "title": "A", "updatedAt": now,
             "targets": [{"type": "domain", "value": "a.com"}]}]
incoming_probe = [{"id": "b", "title": "B", "updatedAt": now,
                   "targets": [{"type": "domain", "value": "b.com"}], "tags": ["t"]}]
st = merge_entries(existing, incoming_probe)
assert st["added"] == 1 and len(existing) == 2
incoming_probe[0]["title"] = "被改坏了"
assert existing[1]["title"] == "B", "合并进来的是引用而不是深拷贝"
print("9 纯函数：入参深拷贝 · 就地改 existing · 统计口径一致")

# 判重口径：www. / 协议 / 端口 / 大小写 / 尾点 / userinfo 都算同一个站
dup_probe = [{"id": "www1", "title": "GitHub", "updatedAt": now,
              "targets": [{"type": "domain", "value": "https://www.GitHub.com:443/x?y#z"}]},
             {"id": "www2", "title": "GitHub", "updatedAt": now,
              "targets": [{"type": "domain", "value": "github.com."}]},
             {"id": "www3", "title": "GitHub", "updatedAt": now,
              "targets": [{"type": "domain", "value": "github.com"}]}]
host_existing = [{"id": "h1", "title": "GitHub", "updatedAt": now,
                  "targets": [{"type": "domain", "value": "github.com"}]}]
st2 = merge_entries(host_existing, dup_probe)
assert st2 == {"added": 0, "updated": 0, "skipped": 3, "total": 3}, f"www. 等写法没判重：{st2}"
# 负对照：域名不同就该进
st3 = merge_entries(host_existing, [{"id": "h2", "title": "GitHub", "updatedAt": now,
                                    "targets": [{"type": "domain", "value": "www.gitlab.com"}]}])
assert st3["added"] == 1, f"不同域名被判成重复了：{st3}"
print("   判重：www./协议/端口/尾点 同一站 → 跳过 · 不同域名 → 新增")

print(f"\n全部通过（临时库在 {tmpdir}，可删）")
shutil.rmtree(tmpdir, ignore_errors=True)
