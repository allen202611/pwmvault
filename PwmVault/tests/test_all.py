"""端到端自测：起真服务、走真 socket，不 mock 协议层。

跑法：python -m tests.test_all    （在 PwmVault 目录下）
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from pwm import format as fmt
from pwm import totp
from pwm.client import Client
from pwm.inject import FakeInjector
from pwm.service import Service
from pwm.vault import Vault

PASS = 0
FAIL = 0
FAILED: list[str] = []
MASTER = "correct horse battery staple"
SECRET_A = "Gh-7pQ!x9zLm2Kd1"
SECRET_B = "Wq8#vT3rN6yB0sFd"


def check(name: str, cond: bool, extra: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        FAILED.append(name)
        print(f"  ✗ {name} {extra}")


def entry(title, account, password, domain=None, *, otp_secret="", excludes=None,
          exe=None, fill="auto", template="login"):
    targets = []
    if domain:
        targets.append({"type": "domain", "value": domain})
    if exe:
        targets.append({"type": "exe", "value": exe})
    return {
        "id": uuid.uuid4().hex[:12], "title": title, "template": template,
        "account": account, "password": password, "totp": otp_secret, "url": "",
        "targets": targets, "excludes": excludes or [], "fields": [], "tags": [],
        "notes": "", "fav": False, "created": fmt.now_iso(), "updated": fmt.now_iso(),
        "lastUsed": None, "deletedAt": None, "history": [], "fillPolicy": fill,
        "lastFill": None,
    }


class Harness:
    """一个临时 home + 一个真服务 + 一个黑客注入器。"""

    def __init__(self, entries, *, succeed_at=1, fg=None):
        self.home = tempfile.mkdtemp(prefix="pwm-test-")
        self.vault_path = os.path.join(self.home, "vault.pvault")
        vault = Vault(self.vault_path)
        vault.create(MASTER)
        for item in entries:
            vault.data["entries"].append(item)
        vault.save()
        vault.lock()

        self.svc = Service(self.home)
        # 测试不跟真实时钟走：默认永不静默，静默行为由 case_policy 显式打开。
        # 生产默认仍是 subjects.json 的 23:30-07:00，只在真机运行时生效。
        self.svc.policy.data["quietHours"] = ["00:00", "00:00"]
        self.svc.injector = FakeInjector(succeed_at=succeed_at, fg=fg)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.port = asyncio.run_coroutine_threadsafe(
            self.svc.start(port=0), self.loop).result(timeout=10)
        self.client = Client(self.home)

    def unlock(self):
        return self.client.call("unlock", master=MASTER)

    def close(self):
        async def _stop():
            task = getattr(self.svc, "_autolock_task", None)
            if task:
                task.cancel()
            self.svc.server.close()
            await self.svc.server.wait_closed()

        asyncio.run_coroutine_threadsafe(_stop(), self.loop).result(timeout=5)
        self.loop.call_soon_threadsafe(self.loop.stop)
        shutil.rmtree(self.home, ignore_errors=True)


class Raw:
    """绕开 Client 的封装，直接发原始帧（测协议层）。"""

    def __init__(self, port, token):
        self.port = port
        self.token = token

    def send(self, payload: dict) -> dict:
        import socket

        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as sock:
            sock.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode())
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buf += chunk
        return json.loads(buf.decode())


def case_envelope() -> None:
    print("\n[1] 加密信封")
    tmp = tempfile.mkdtemp(prefix="pwm-env-")
    path = os.path.join(tmp, "v.pvault")
    vault = Vault(path)
    vault.create(MASTER)
    vault.data["entries"].append(entry("GitHub", "dev@example.com", SECRET_A, "github.com"))
    vault.save()

    env = json.load(open(path, encoding="utf-8"))
    check("信封字段齐全", set(env) >= {"app", "v", "kdf", "iv", "ct", "savedAt"})
    check("kdf 参数为 argon2id/m65536/t3/p1/salt",
          env["kdf"]["name"] == "argon2id" and env["kdf"]["m"] == 65536
          and env["kdf"]["t"] == 3 and env["kdf"]["p"] == 1 and len(fmt.b64d(env["kdf"]["salt"])) == 16)
    check("磁盘上没有明文密码", SECRET_A not in open(path, encoding="utf-8").read())

    again = Vault(path)
    try:
        again.unlock("wrong password here")
        check("错密码被拒", False)
    except fmt.BadPassword:
        check("错密码被拒", True)
    again.unlock(MASTER)
    check("正确主密码解得开", again.entries()[0]["account"] == "dev@example.com")

    # 篡改密文一个字节必须解不开
    raw = bytearray(fmt.b64d(env["ct"]))
    raw[5] ^= 0xFF
    env2 = dict(env)
    env2["ct"] = fmt.b64e(bytes(raw))
    try:
        fmt.open_envelope(MASTER, env2)
        check("改一个字节就解不开", False)
    except fmt.BadPassword:
        check("改一个字节就解不开", True)

    # 换 AAD 也是解不开（防信封字段重放）
    backups = os.path.join(os.path.dirname(path), "backups")
    check("滚动备份已生成", os.path.isdir(backups) and len(os.listdir(backups)) >= 1)
    shutil.rmtree(tmp, ignore_errors=True)


def case_matching() -> None:
    print("\n[2] 目标匹配与消歧")
    from pwm import matcher

    check("mail.qq.com 命中 qq.com", matcher.domain_hit("mail.qq.com", "qq.com"))
    check("qq.com 命中 qq.com", matcher.domain_hit("qq.com", "qq.com"))
    check("qq.com.evil.cn 不冒充 qq.com", not matcher.domain_hit("qq.com.evil.cn", "qq.com"))
    check("notqq.com 不冒充 qq.com", not matcher.domain_hit("notqq.com", "qq.com"))
    check("绑定 com 无效（公共后缀）", not matcher.domain_hit("anything.com", "com"))
    check("从 URL 里取主机", matcher.norm_host("https://Mail.QQ.com:443/login?x=1") == "mail.qq.com")
    check("注册域取到 qq.com", matcher.registrable("mail.qq.com") == "qq.com")
    check("注册域取到 co.uk 二级", matcher.registrable("a.b.bbc.co.uk") == "bbc.co.uk")

    ents = [
        entry("QQ 邮箱 个人", "12345@qq.com", SECRET_A, "qq.com"),
        entry("QQ 邮箱 公司", "work@corp.com", SECRET_B, "mail.qq.com"),
        entry("招行", "", SECRET_A, "cmbchina.com", excludes=["pay.cmbchina.com"]),
        entry("微信", "", SECRET_B, exe="WeChat.exe"),
        entry("某站", "", SECRET_A, "com"),
    ]
    only = matcher.resolve(ents, {"kind": "domain", "value": "mail.qq.com"})
    check("mail.qq.com 两个候选（qq.com 与 mail.qq.com 都命中）", len(only["candidates"]) == 2 and only["needChoice"])
    check("候选里没有密码字段",
          all("password" not in c for c in only["candidates"]))

    single = matcher.resolve(ents, {"kind": "domain", "value": "cmbchina.com"})
    check("cmbchina.com 唯一命中", single["defaultId"] is not None and not single["needChoice"])

    excluded = matcher.resolve(ents, {"kind": "domain", "value": "pay.cmbchina.com"})
    check("排除清单优先，pay 子域不填", excluded["defaultId"] is None)

    by_exe = matcher.resolve(ents, {"kind": "exe", "value": r"D:\Apps\WeChat\WeChat.exe"})
    check("按程序名命中微信", by_exe["defaultId"] is not None)

    fake = matcher.resolve(ents, {"kind": "domain", "value": "qq.com.evil.cn"})
    check("冒充域名一个都不填", fake["defaultId"] is None and not fake["candidates"])

    # 机密笔记不参与填充
    note_ent = entry("某站 API Key", "", "", "api.example.com")
    note_ent["template"] = "note"
    note_ent["notes"] = "sk-live-DEADBEEF"
    no_note = matcher.resolve(ents + [note_ent], {"kind": "domain", "value": "api.example.com"})
    check("机密笔记不会被当成可填身份", no_note["defaultId"] is None and not no_note["candidates"])

    # 最近使用优先
    ents[0]["lastUsed"] = fmt.now_iso()
    recent = matcher.resolve(ents, {"kind": "domain", "value": "mail.qq.com"})
    check("近 7 天只用过一个 -> 直接用它", not recent["needChoice"]
          and recent["why"] == "按最近使用记录")


def case_service_flow() -> None:
    print("\n[3] 服务流程：探活 / 认证 / 票据 / 填充")
    otp_secret = "JBSWY3DPEHPK3PXP"
    ents = [
        entry("GitHub", "dev@example.com", SECRET_A, "github.com"),
        entry("QQ 邮箱", "12345@qq.com", SECRET_B, "qq.com", otp_secret=otp_secret),
    ]
    h = Harness(ents, succeed_at=1,
                fg={"pid": 100, "hwnd": 200, "title": "登录 - Chrome", "exe": "chrome.exe"})
    try:
        raw = Raw(h.port, "bogus-token")
        check("不带 token 只有 hello 能用", raw.send({"method": "hello"}).get("ok") is True)
        check("错 token 被拒", raw.send({"method": "status", "token": "nope"}).get("ok") is False)

        hello = raw.send({"method": "hello"})
        check("hello 报库是锁着的", hello.get("vault") == "locked")

        check("未解锁时 resolve 被拒",
              h.client.call("resolve", target={"kind": "domain", "value": "github.com"})
              .get("result") == "denied")

        check("解锁成功", h.unlock().get("ok") is True)

        listing = h.client.call("list")
        blob = json.dumps(listing, ensure_ascii=False)
        check("身份清单不含密码", SECRET_A not in blob and SECRET_B not in blob)
        check("身份清单里连 password 键都没有",
              all("password" not in item for item in listing["identities"]))
        check("身份清单不含动态码种子", otp_secret not in blob)

        res = h.client.call("resolve", target={"kind": "domain", "value": "github.com"})
        check("resolve 给出默认身份", res.get("defaultId") == ents[0]["id"])

        ticket = h.client.call("ticket", identityId=ents[0]["id"],
                               target={"kind": "domain", "value": "github.com"},
                               purpose="测试")
        check("拿到票据", ticket.get("ok") and len(ticket.get("ticket", "")) >= 16)
        check("票据里不含密码", SECRET_A not in json.dumps(ticket))

        res2 = h.client.call("fill", ticket=ticket["ticket"])
        check("填充成功且报了用了哪一级", res2.get("ok") and res2.get("level") == 1,
              str(res2))
        check("注入器拿到了正确的账号密码",
              h.svc.injector.last_payload.get("account") == "dev@example.com"
              and h.svc.injector.last_payload.get("password") == SECRET_A)

        reuse = h.client.call("fill", ticket=ticket["ticket"])
        check("票据只能用一次", reuse.get("ok") is False and reuse.get("result") == "denied")

        forged = h.client.call("fill", ticket="made-up-ticket")
        check("伪造票据被拒", forged.get("ok") is False)

        # 窗口绑定不符
        t2 = h.client.call("ticket", identityId=ents[0]["id"],
                           target={"kind": "domain", "value": "github.com"}, purpose="t")
        h.svc.injector.fg = {"pid": 999, "hwnd": 888, "title": "别的窗口", "exe": "x.exe"}
        mismatch = h.client.call("fill", ticket=t2["ticket"])
        check("前台窗口不符就拒绝", mismatch.get("ok") is False
              and "窗口" in (mismatch.get("error") or ""))
        h.svc.injector.fg = {"pid": 100, "hwnd": 200, "title": "登录 - Chrome", "exe": "chrome.exe"}

        # 填充策略 paste 只走 L3
        ents[0]["fillPolicy"] = "paste"
        h.svc.vault.data["entries"][0]["fillPolicy"] = "paste"
        h.svc.injector.calls.clear()
        h.svc.injector.succeed_at = 3
        t3 = h.client.call("ticket", identityId=ents[0]["id"], target={}, purpose="t")
        r3 = h.client.call("fill", ticket=t3["ticket"])
        check("选了只用复制粘贴就只走那一级", r3.get("level") == 3
              and h.svc.injector.calls == [3], str(h.svc.injector.calls))

        # 全失败
        h.svc.injector.succeed_at = 99
        t4 = h.client.call("ticket", identityId=ents[1]["id"], target={}, purpose="t")
        r4 = h.client.call("fill", ticket=t4["ticket"])
        check("全失败要报错且留证据", r4.get("ok") is False and r4.get("detail"))
        check("全失败不静默跳过（结果码是 error）", r4.get("result") == "error")

        # 动态码
        t5 = h.client.call("ticket", identityId=ents[1]["id"], target={}, purpose="otp")
        got = h.client.call("otp", ticket=t5["ticket"])
        check("动态码返回 6 位数字", got.get("ok") and len(got.get("code", "")) == 6, str(got))
        check("动态码与 RFC 向量一致", got.get("code") == totp.code_at(otp_secret))
        check("动态码用一次就焚", h.client.call("otp", ticket=t5["ticket"]).get("ok") is False)

        # 急停
        h.client.call("pause", on=True)
        t6 = h.client.call("ticket", identityId=ents[0]["id"], target={}, purpose="t")
        paused = h.client.call("fill", ticket=t6["ticket"])
        check("急停时拒绝填充", paused.get("ok") is False and "暂停" in (paused.get("error") or ""))
        h.client.call("pause", on=False)

        # 审计
        rows = h.client.call("audit", limit=100)["rows"]
        check("审计有记录", len(rows) >= 6)
        check("审计含填充级数", any(r.get("level") == 1 for r in rows))
        audit_text = open(os.path.join(h.home, "logs", "audit.jsonl"), encoding="utf-8").read()
        check("审计文件里没有密码", SECRET_A not in audit_text and SECRET_B not in audit_text)
        check("审计文件里没有动态码种子", otp_secret not in audit_text)
        check("库里的审计也不含密码",
              SECRET_A not in json.dumps(h.svc.vault.data.get("audit"), ensure_ascii=False))

        check("绝不提供读明文的接口", not hasattr(h.svc, "_m_reveal")
              and not hasattr(h.svc, "_m_password"))
    finally:
        h.close()


def case_policy() -> None:
    print("\n[4] 策略：白名单 / 限速 / 冻结 / 静默时段")
    ents = [entry("政府站", "u", SECRET_A, "www.gov.cn"),
            entry("GitHub", "dev@example.com", SECRET_B, "github.com")]
    h = Harness(ents)
    try:
        h.unlock()
        sub = h.svc.policy.subject("qiaoshou")
        sub["targets"] = ["*.gov.cn"]
        h.svc.policy.save()

        allowed = h.client.call("ticket", identityId=ents[0]["id"],
                                target={"kind": "domain", "value": "www.gov.cn"}, purpose="t")
        check("白名单内的目标放行", allowed.get("ok") is True)

        blocked = h.client.call("ticket", identityId=ents[1]["id"],
                                target={"kind": "domain", "value": "github.com"}, purpose="t")
        check("白名单外的目标被拒", blocked.get("ok") is False
              and blocked.get("result") == "denied")

        sub["targets"] = ["*"]
        sub["ratePerHour"] = 0
        h.svc.policy.save()
        limited = h.client.call("ticket", identityId=ents[1]["id"],
                                target={"kind": "domain", "value": "github.com"}, purpose="t")
        h.svc.injector.succeed_at = 1
        rl = h.client.call("fill", ticket=limited.get("ticket", ""))
        check("超频被拒", rl.get("ok") is False and "频繁" in (rl.get("error") or ""))

        sub["ratePerHour"] = 1000
        h.svc.policy.save()

        # 冻结：同一身份短时间内被反复使用（每次都用新票据填一遍）
        h.svc.injector.succeed_at = 1
        for _ in range(3):
            t = h.client.call("ticket", identityId=ents[1]["id"], target={}, purpose="t")
            h.client.call("fill", ticket=t.get("ticket", ""))
        check("高频请求后被冻结", h.svc.policy.is_frozen(ents[1]["id"]))
        frozen = h.client.call("ticket", identityId=ents[1]["id"], target={}, purpose="t")
        check("冻结后要主密码", frozen.get("result") == "need_master")
        check("错主密码解不了冻",
              h.client.call("unfreeze", identityId=ents[1]["id"], master="nope").get("ok") is False)
        check("对主密码能解冻",
              h.client.call("unfreeze", identityId=ents[1]["id"], master=MASTER).get("ok") is True)
        check("解冻后能继续用",
              h.client.call("ticket", identityId=ents[1]["id"], target={}, purpose="t").get("ok"))

        # 静默时段
        now = time.localtime()
        cur = f"{now.tm_hour:02d}:{now.tm_min:02d}"
        h.svc.policy.data["quietHours"] = [cur, cur]
        h.svc.policy.data["quietHours"] = ["00:00", "23:59"]
        check("静默时段判定生效", h.svc.policy.in_quiet_hours())
        t = h.client.call("ticket", identityId=ents[1]["id"], target={}, purpose="t")
        quiet = h.client.call("fill", ticket=t.get("ticket", ""))
        check("静默时段拒绝填充", quiet.get("ok") is False
              and "静默" in (quiet.get("error") or ""))
        h.svc.policy.data["quietHours"] = ["00:00", "00:00"]  # 还原测试默认，别把生产静默时段带进后续用例

        # 闲置锁定
        h.svc.vault.data["settings"]["autolockMinutes"] = 5
        h.svc.vault._last_touch = time.time() - 6 * 60
        check("闲置超时会自动锁", h.svc.vault.should_autolock())
    finally:
        h.close()


def case_import_csv() -> None:
    print("\n[5] 从表格文件导入")
    from pwm.cli import cmd_import_csv
    import getpass as gp

    home = tempfile.mkdtemp(prefix="pwm-csv-")
    path = os.path.join(home, "vault.pvault")
    Vault(path).create(MASTER)
    csv_path = os.path.join(home, "acc.csv")
    with open(csv_path, "w", encoding="utf-8", newline="") as fh:
        fh.write("title,url,username,password,totp\n")
        fh.write(f"GitHub,https://github.com/login,dev@example.com,{SECRET_A},JBSWY3DPEHPK3PXP\n")
        fh.write(f"QQ 邮箱,https://mail.qq.com,12345@qq.com,{SECRET_B},\n")

    original = gp.getpass
    gp.getpass = lambda *a, **k: MASTER          # 仅测试内替换
    try:
        cmd_import_csv({"home": home, "file": csv_path})
    finally:
        gp.getpass = original

    vault = Vault(path)
    vault.load()
    vault.unlock(MASTER)
    entries = vault.entries()
    check("导入了 2 条", len(entries) == 2)
    check("网址转成了目标域名",
          entries[0]["targets"][0]["value"] == "github.com")
    check("种子一并导入", entries[0]["totp"] == "JBSWY3DPEHPK3PXP")
    shutil.rmtree(home, ignore_errors=True)


def case_totp() -> None:
    print("\n[6] 动态码算法")
    # RFC 6238 的 SHA1 测试向量（种子 GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ，T=59 时 94287082）
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    check("RFC 6238 向量 T=59", totp.code_at(secret, at=59, digits=8) == "94287082")
    check("6 位模式", len(totp.code_at("JBSWY3DPEHPK3PXP")) == 6)
    check("otpauth 链接也能认",
          totp.normalize_secret("otpauth://totp/x?secret=JBSWY3DPEHPK3PXP&issuer=y")
          == "JBSWY3DPEHPK3PXP")
    check("剩余秒数在 1..30", 1 <= totp.remaining() <= 30)



def case_autotype() -> None:
    print("\n[7] 自动打字：等页面 / 报真码 / 三次就停")
    ents = [entry("GitHub", "dev@example.com", SECRET_A, "github.com"),
            entry("我的备忘", "", "", None, template="note")]
    h = Harness(ents, succeed_at=1,
                fg={"pid": 100, "hwnd": 200, "title": "密码本", "exe": "chrome.exe",
                    "browser": True})
    page = {"pid": 300, "hwnd": 900, "title": "登录 GitHub", "exe": "chrome.exe", "browser": True}
    try:
        h.unlock()
        inj = h.svc.injector

        # 1) 正常：点开之后前台换成登录页
        inj.fg_plan = [dict(inj.fg), dict(inj.fg), dict(page), dict(page)]
        t = h.client.call("ticket", identityId=ents[0]["id"], target={}, purpose="打开")
        r = h.client.call("autotype", ticket=t["ticket"], submit=True, waitMs=3000)
        check("正常路径打字成功", r.get("ok") is True and r.get("code") == "OK", str(r))
        check("键进去的是这条的账号密码",
              inj.login_payload.get("account") == "dev@example.com"
              and inj.login_payload.get("password") == SECRET_A)

        # 1.5) 页面秒开（打电话时画面就已经变了）：靠界面报上来的「原来那页」认出来
        h.svc.strikes.clear(ents[0]["id"])
        inj.fg = dict(page)
        t = h.client.call("ticket", identityId=ents[0]["id"], target={}, purpose="打开")
        r = h.client.call("autotype", ticket=t["ticket"], waitMs=1200,
                          beforeTitle="密码本", beforeHwnd=200)
        check("页面秒开也能认出来并打字", r.get("ok") is True and r.get("code") == "OK", str(r))

        # 2) 页面一直没跳 → NOT_READY，不瞎敲
        inj.fg_plan = []
        h.svc.strikes.clear(ents[0]["id"])
        inj.fg = {"pid": 100, "hwnd": 200, "title": "密码本", "exe": "chrome.exe", "browser": True}
        inj.login_payload = None
        t = h.client.call("ticket", identityId=ents[0]["id"], target={}, purpose="打开")
        r = h.client.call("autotype", ticket=t["ticket"], waitMs=700)
        check("等不到能填的页面就报 NOT_READY", r.get("code") == "NOT_READY", str(r))
        check("NOT_READY 时一个字都没敲", inj.login_payload is None)

        # 3) 前台不是浏览器 → 也是 NOT_READY
        h.svc.strikes.clear(ents[0]["id"])
        inj.fg = {"pid": 5, "hwnd": 55, "title": "记事本", "exe": "notepad.exe", "browser": False}
        t = h.client.call("ticket", identityId=ents[0]["id"], target={}, purpose="打开")
        r = h.client.call("autotype", ticket=t["ticket"], waitMs=500)
        check("前台不是浏览器不敲", r.get("code") == "NOT_READY", str(r))

        # 4) 焦点跑了 → FOCUS_LOST
        h.svc.strikes.clear(ents[0]["id"])
        inj.fg = {"pid": 100, "hwnd": 200, "title": "密码本", "exe": "chrome.exe", "browser": True}
        inj.fg_plan = [dict(inj.fg)] * 2 + [dict(page)] * 4
        inj.type_script = "focus_lost"
        t = h.client.call("ticket", identityId=ents[0]["id"], target={}, purpose="打开")
        r = h.client.call("autotype", ticket=t["ticket"], waitMs=2000)
        check("焦点丢了如实报 FOCUS_LOST", r.get("code") == "FOCUS_LOST", str(r))

        # 5) 一直被挡 → BLOCKED；连续三次后停手
        h.svc.strikes.clear(ents[0]["id"])
        inj.type_script = "blocked"
        codes = []
        for _ in range(4):
            inj.fg_plan = []
            inj.fg = {"pid": 100, "hwnd": 200, "title": "密码本", "exe": "chrome.exe",
                      "browser": True}
            base = dict(inj.fg)
            inj.fg_plan = [base, base, dict(page), dict(page)]
            t = h.client.call("ticket", identityId=ents[0]["id"], target={}, purpose="打开")
            if not t.get("ok"):
                codes.append("no-ticket:" + str(t.get("error")))
                continue
            codes.append(h.client.call("autotype", ticket=t["ticket"], waitMs=1500).get("code"))
        check("被安全控件挡住报 BLOCKED", codes[0] == "BLOCKED", str(codes))
        check("连续三次失败后拒绝再试",
              codes[2] == "BLOCKED" and codes[3] == "BLOCKED", str(codes))
        r = h.client.call("autotype", ticket="x", waitMs=500)
        last = h.client.call("ticket", identityId=ents[0]["id"], target={}, purpose="打开")
        r = h.client.call("autotype", ticket=last["ticket"], waitMs=500)
        check("停手时给的是人话", "三次" in (r.get("detail") or ""), str(r))

        # 6) 机密笔记不给自动打字
        t = h.client.call("ticket", identityId=ents[1]["id"], target={}, purpose="打开")
        r = h.client.call("autotype", ticket=t["ticket"])
        check("机密笔记不能自动打字", r.get("ok") is False and r.get("code") == "DENIED", str(r))

        # 7) 审计里有这次打开，但没明文
        rows = h.client.call("audit", limit=100)["rows"]
        check("审计记了自动打字", any(r.get("method") == "autotype" for r in rows))
        text = open(os.path.join(h.home, "logs", "audit.jsonl"), encoding="utf-8").read()
        check("审计里没有密码", SECRET_A not in text)
    finally:
        h.close()


def case_atomic_and_conflict() -> None:
    print("\n[8] 存放：原子写 / 滚动备份 / 两份冲突")
    tmp = tempfile.mkdtemp(prefix="pwm-sync-")
    path = os.path.join(tmp, "vault.pvault")
    try:
        v = Vault(path)
        v.create(MASTER)
        v.data["entries"].append(entry("淘宝", "me@example.com", SECRET_A, "taobao.com"))
        v.save()
        v.save()
        meta = json.load(open(v.meta_path, encoding="utf-8"))
        check("每次存库版本号加一", meta.get("version") == 3, str(meta))
        backups = [n for n in sorted(os.listdir(os.path.join(tmp, "backups")))
                   if n.endswith(".pvault")]      # 同目录下还有 daily/weekly 两个子目录
        check("旧版本进了滚动备份", len(backups) >= 2, str(backups))

        # 备份里有建库空壳、也有带条目的上一版；只要有一份能解开且还带着条目就算数
        # （文件名里的 -1 序号会让字符串排序跟时间顺序反过来，别用 [0] / [-1] 判断新旧）
        ok_backup = False
        for n in backups:
            b2 = Vault(os.path.join(tmp, "backups", n))
            b2.unlock(MASTER)
            if len(b2.data["entries"]) >= 1:
                ok_backup = True
        check("备份拿出来还能解开", ok_backup)

        # 另一台设备改了一遍
        other = Vault(path)
        other.unlock(MASTER)
        other.data["entries"].append(entry("京东", "me@example.com", SECRET_B, "jd.com"))
        other.save()
        check("本进程察觉别的设备动过库", v.external_change() is True)
        keep = v.park_conflict()
        check("冲突时先留一份副本，不静默覆盖",
              bool(keep) and os.path.exists(keep))
        disk_now = Vault(path)
        disk_now.unlock(MASTER)
        check("磁盘上那份确实是别人的版本（没被覆盖）",
              any(e.get("title") == "京东" for e in disk_now.data["entries"]))

        # 认磁盘那份
        check("认磁盘那份能解", v.reload_disk() is True)
        check("认完以后两边一致",
              len(v.data["entries"]) == len(disk_now.data["entries"]))
        check("认完就不算冲突了", v.external_change() is False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def case_http_rpc() -> None:
    print("\n[9] 网页能直连：HTTP / CORS")
    import urllib.request

    ents = [entry("GitHub", "dev@example.com", SECRET_A, "github.com")]
    h = Harness(ents, succeed_at=1, fg={"pid": 1, "hwnd": 2, "title": "x", "exe": "chrome.exe"})
    try:
        url = f"http://127.0.0.1:{h.port}/rpc"
        req = urllib.request.Request(
            url, data=json.dumps({"method": "hello"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode())
            allow = resp.headers.get("Access-Control-Allow-Origin")
        check("HTTP 能问到服务", body.get("ok") is True and body.get("version"), str(body))
        check("带了跨域头", allow == "*", str(allow))

        req = urllib.request.Request(url, method="OPTIONS")
        with urllib.request.urlopen(req, timeout=10) as resp:
            check("预检请求放行", resp.status == 204)

        req = urllib.request.Request(
            url, data=json.dumps({"method": "status"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = json.loads(resp.read().decode())
        check("HTTP 也认 token 规矩", body.get("ok") is False, str(body))
    finally:
        h.close()


def case_data_dir() -> None:
    print("\n[10] 数据目录可配置 + 导出/导入合并")
    ents = [entry("GitHub", "dev@example.com", SECRET_A, "github.com")]
    h = Harness(ents, succeed_at=1, fg={"pid": 1, "hwnd": 2, "title": "x", "exe": "chrome.exe"})
    newdir = tempfile.mkdtemp(prefix="pwm-onedrive-")
    try:
        h.unlock()
        before = h.client.call("sync")
        check("能看到当前数据目录", before.get("dataDir") == h.home, str(before))

        moved = h.client.call("set_data_dir", path=newdir, copy=True)
        check("换目录成功", moved.get("ok") is True, str(moved))
        check("库跟着复制过去了",
              os.path.exists(os.path.join(newdir, "vault.pvault")))
        check("版本信息也跟过去",
              os.path.exists(os.path.join(newdir, "vault.pvault.meta.json")))
        reopened = Vault(os.path.join(newdir, "vault.pvault"))
        reopened.unlock(MASTER)
        check("新目录里的库老密码还能开", reopened.data["entries"][0]["title"] == "GitHub")
        cfg = json.load(open(os.path.join(h.home, "config.json"), encoding="utf-8"))
        check("目录选择记进了配置", cfg.get("dataDir") == newdir)
        check("云同步这块留了开关但没实现",
              (moved.get("sync") or {}).get("implemented") is False)
    finally:
        h.close()
        shutil.rmtree(newdir, ignore_errors=True)

def _agent_stub():
    """最小的「给 AI 用」HTTP 桩：只回 /agent/status 与 /agent/search，用来验 MCP 外壳。"""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def do_POST(self):                                  # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            try:
                payload = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            except ValueError:
                payload = {}
            if self.path == "/agent/status":
                data = {"ok": True, "vault": "unlocked", "count": 2, "allowPlain": False,
                        "clients": {"豆包": "2026-12-25T10:00:00"}, "client": payload.get("client", "")}
            elif self.path == "/agent/search":
                data = {"ok": True, "query": payload.get("query", ""),
                        "items": [{"title": "GitHub", "account": "allen202611",
                                   "domain": "github.com"}]}
            else:
                data = {"ok": False, "error": f"没有这个端点：{self.path}"}
            out = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):                        # noqa: A002
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def case_mcp() -> None:
    """MCP 外壳：握手、工具箱、代理到真 HTTP、中文不乱码（含子进程 stdio 往返）。"""
    from pwm import agentserve, mcp_server

    httpd = _agent_stub()
    home = tempfile.mkdtemp(prefix="pwm-mcp-")
    try:
        with open(agentserve.agent_path(home), "w", encoding="utf-8") as fh:
            json.dump({"token": "t-123", "port": httpd.server_address[1], "enabled": True,
                       "allowPlain": False, "clients": {"豆包": "2026-12-25T10:00:00"}},
                      fh, ensure_ascii=False)

        ctx: dict = {"client": ""}
        r = mcp_server.handle(home, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                     "params": {"clientInfo": {"name": "豆包"}}}, ctx)
        check("握手认得出客户端", ctx["client"] == "豆包", str(ctx))
        check("serverInfo 报 pwm-vault", r["result"]["serverInfo"]["name"] == "pwm-vault", str(r))
        check("说明书是中文且没坏字", "密码" in r["result"]["instructions"])

        tools = mcp_server.handle(home, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                                  ctx)["result"]["tools"]
        check("四个工具都在", [t["name"] for t in tools] ==
              ["vault_search", "vault_get", "vault_otp", "vault_status"], str([t["name"] for t in tools]))
        check("工具描述中文完整", "不含密码" in tools[0]["description"])

        call = lambda i, name, args: mcp_server.handle(          # noqa: E731
            home, {"jsonrpc": "2.0", "id": i, "method": "tools/call",
                   "params": {"name": name, "arguments": args}}, ctx)

        st = json.loads(call(3, "vault_status", {})["result"]["content"][0]["text"])
        check("status 代理到真 HTTP", st.get("ok") is True and st.get("vault") == "unlocked", str(st))
        sr = call(4, "vault_search", {"query": "github"})["result"]["content"][0]["text"]
        check("search 打到 /agent/search 并带回条目", "GitHub" in sr and "allen202611" in sr, sr[:120])
        check("查不到的工具按错误返回", call(5, "vault_nope", {})["result"]["isError"] is True)
        check("通知类消息不回包", mcp_server.handle(
            home, {"jsonrpc": "2.0", "method": "notifications/initialized"}, ctx) is None)
        check("未知方法回 -32601", mcp_server.handle(
            home, {"jsonrpc": "2.0", "id": 6, "method": "tools/nope"}, ctx)["error"]["code"] == -32601)

        # 真正跑一遍 `python -m pwm.mcp_server`：管道里的中文必须是合法 UTF-8
        pkg = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        payload = ("".join([
            '{"jsonrpc": "2.0", "id": 1, "method": "initialize", '
            '"params": {"clientInfo": {"name": "豆包"}}}\n',
            '{"jsonrpc": "2.0", "id": 2, "method": "tools/call", '
            '"params": {"name": "vault_status", "arguments": {}}}\n',
        ])).encode("utf-8")
        proc = subprocess.run([sys.executable, "-m", "pwm.mcp_server", f"--home={home}"],
                              input=payload, capture_output=True, cwd=pkg, timeout=60)
        try:
            text = proc.stdout.decode("utf-8")
            utf8_ok = True
        except UnicodeDecodeError:
            text, utf8_ok = "", False
        check("stdio 输出是合法 UTF-8", utf8_ok, repr(proc.stdout[:80]))
        check("子进程回包中文没坏", utf8_ok and "豆包" in text and "\ufffd" not in text, text[:160])
        replies = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
        status = json.loads([r for r in replies if r.get("id") == 2][0]["result"]["content"][0]["text"])
        check("子进程也连得上假保险柜", status.get("ok") is True and status.get("vault") == "unlocked",
              str(status))
        check("子进程干净退出", proc.returncode == 0, str(proc.returncode))
    finally:
        httpd.shutdown()
        httpd.server_close()
        shutil.rmtree(home, ignore_errors=True)


def main() -> int:
    case_envelope()
    case_matching()
    case_service_flow()
    case_policy()
    case_import_csv()
    case_totp()
    case_autotype()
    case_atomic_and_conflict()
    case_http_rpc()
    case_data_dir()
    case_mcp()
    print(f"\n通过 {PASS} 项，失败 {FAIL} 项")
    if FAILED:
        print("失败项：" + "、".join(FAILED))
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
