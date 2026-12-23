"""演示库：S0 观感原型用的**真实** pwm-v2 信封。

为什么要有这层：
    S0 的解锁屏必须真的验密码、真的解出条目再进列表屏，
    否则"解锁"只是动画，用户一看就知道是假的。
    而用户机器上还没有库（%LOCALAPPDATA%\\PwmVault 不存在），
    所以造一个真实的库文件，但**只在 work/demo-data 下**，绝不碰用户数据目录。

红线遵守：
    - 直接调用 pwm.vault 生产代码建库/写库，不自己拼 JSON、不碰 fmt 的字节格式。
    - 字段与网页版 #demo 同一套（见 src/app.js 1583-1592），保证双向互开。
    - 不写迁移脚本。
"""
from __future__ import annotations

import os
import sys
import uuid

_APP_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(_APP_DIR)
_PWM_ROOT = os.path.join(_REPO, "PwmVault")
if _PWM_ROOT not in sys.path:
    sys.path.insert(0, _PWM_ROOT)

from pwm import format as fmt  # noqa: E402
from pwm.vault import Vault  # noqa: E402

DEMO_MASTER = "demo123"


def _mk(now: str, **kw) -> dict:
    """与网页版 mk() 同构的条目工厂。"""
    item = {
        "id": uuid.uuid4().hex[:12],
        "title": "",
        "template": "login",
        "account": "",
        "password": "",
        "totp": "",
        "url": "",
        "targets": [],
        "excludes": [],
        "fields": [],
        "tags": [],
        "notes": "",
        "fav": False,
        "expiresAt": "",
        "createdAt": now,
        "updatedAt": now,
        "lastUsedAt": None,
        "deletedAt": None,
        "history": [],
    }
    item.update(kw)
    return item


def seed_entries(now: str) -> list[dict]:
    """5 个站点 / 6 个登录身份 / 1 条备注——够撑满一屏列表，又不至于刷屏。"""
    return [
        _mk(now, title="微信", template="app", account="138****6688",
            password="Wx@2024#7fLq", targets=[{"type": "exe", "value": "WeChat.exe"}],
            logins=[{"kind": "手机", "value": "138 0000 6688"},
                    {"kind": "用户名", "value": "lei13069937"}],
            tags=["常用"], fav=True, lastUsedAt=now),
        _mk(now, title="GitHub", account="dev@example.com", password="Gh#9pQm2Vt7xR",
            url="https://github.com/login",
            targets=[{"type": "domain", "value": "github.com"}],
            logins=[{"kind": "邮箱", "value": "dev.backup@example.com"},
                    {"kind": "用户名", "value": "leidev"}],
            tags=["工作"], totp="JBSWY3DPEHPK3PXP", lastUsedAt=now),
        _mk(now, title="GitHub（公司号）", account="work@corp.com", password="Wk$3nR7vBq1zY",
            url="https://github.com/login",
            targets=[{"type": "domain", "value": "github.com"}], tags=["工作"]),
        _mk(now, title="招商银行", template="card", account="6225****1234",
            password="CmB!8823kLz", url="https://www.cmbchina.com",
            targets=[{"type": "domain", "value": "cmbchina.com"}],
            fields=[{"k": "持卡人", "v": "张三", "secret": False},
                    {"k": "有效期", "v": "09/28", "secret": False},
                    {"k": "安全码", "v": "123", "secret": True}],
            tags=["常用"], fav=True),
        _mk(now, title="QQ 邮箱", account="12345@qq.com", password="qq123456",
            url="https://mail.qq.com", targets=[{"type": "domain", "value": "qq.com"}]),
        _mk(now, title="公司 VPN", account="zhangsan@corp.com", password="VpN#55kQm9",
            targets=[{"type": "domain", "value": "vpn.corp.com"}], tags=["工作"]),
        _mk(now, title="Wi-Fi 家里路由器", template="note",
            notes="账号 admin / 密码 见抽屉便签\n后台 192.168.1.1", tags=["备用"]),
    ]


def default_path() -> str:
    """开发/演示库放在 PwmVault-Dev 下，与用户真实库（PwmVault）物理隔离。"""
    root = os.environ.get("PWMVAULT_DEV_DIR") or os.path.join(
        os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "PwmVault-Dev")
    return os.path.join(root, "demo-data", "vault.pvault")


def ensure(path: str | None = None, master: str = DEMO_MASTER) -> Vault:
    """库不存在就建一个并灌演示数据；已存在就原样打开（幂等）。"""
    path = path or default_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    vault = Vault(path)
    if not vault.exists:
        vault.create(master)          # create 成功后已是解锁态
        now = fmt.now_iso()
        for entry in seed_entries(now):
            vault.upsert(entry)
        vault.lock()                  # 交回锁屏，让它自己走一遍真实解锁
    return vault


if __name__ == "__main__":
    v = ensure()
    print("库：", v.path, "存在=", v.exists)
    v.unlock(DEMO_MASTER)
    for e in v.entries():
        print(f"  {e['template']:6s} {e['title']:16s} {e['account']}")
