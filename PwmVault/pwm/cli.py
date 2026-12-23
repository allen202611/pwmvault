"""命令行。巧手剧本里可以直接写这些命令。

    pwm serve                     起服务
    pwm init                      建库（第一次）
    pwm status | hello            看状态
    pwm resolve --target mail.qq.com
    pwm fill  --target mail.qq.com [--identity "QQ 邮箱"] [--otp] [--no-submit]
    pwm otp   --target mail.qq.com [--identity ...]
    pwm audit [--limit 20]
    pwm pause / resume / lock / unlock
    pwm import-csv 账号表.csv      把表格导进服务端的库
"""
from __future__ import annotations

import argparse
import csv
import getpass
import json
import os
import sys
import uuid

from . import format as fmt
from .client import Client, ClientError
from .matcher import norm_host
from .service import Service, default_home
from .vault import Vault


def _print(obj: dict, as_json: bool = False) -> None:
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=2))
        return
    if obj.get("ok") is False:
        line = f"✗ {obj.get('error') or '失败'}"
        if obj.get("result"):
            line += f"（{obj['result']}）"
        if obj.get("detail"):
            line += f"　{obj['detail']}"
        print(line)
        return
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def _target(args: dict) -> dict:
    if args.get("exe"):
        return {"kind": "exe", "value": args["exe"]}
    if args.get("window"):
        return {"kind": "window", "value": args["window"]}
    return {"kind": "domain", "value": args.get("target") or ""}


# ---------- 本地命令 ----------

def cmd_serve(args) -> int:
    import asyncio

    svc = Service(args["home"])

    async def run() -> None:
        port = await svc.start(port=args["port"])
        print(f"密码本服务已启动：127.0.0.1:{port}")
        print(f"数据目录：{svc.home}")
        print(f"填充方式：{svc.injector.name}")
        await asyncio.Event().wait()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("\n已停止")
    return 0


def cmd_init(args) -> int:
    home = os.path.abspath(args["home"] or default_home())
    path = os.path.join(home, "vault.pvault")
    vault = Vault(path)
    if vault.exists:
        print(f"库已存在：{path}")
        return 1
    first = getpass.getpass("设一个主密码（12 位以上，别人猜不到）：")
    if len(first) < 12:
        print("太短了，至少 12 位")
        return 1
    if first != getpass.getpass("再输一次："):
        print("两次不一样")
        return 1
    os.makedirs(home, exist_ok=True)
    vault.create(first)
    print(f"✓ 已建库：{path}")
    print("下一步：pwm import-csv 账号表.csv 把老账号导进来，或 pwm serve 起服务")
    return 0


def cmd_import_csv(args) -> int:
    home = os.path.abspath(args["home"] or default_home())
    vault = Vault(os.path.join(home, "vault.pvault"))
    if not vault.exists:
        print("还没建库，先跑 pwm init")
        return 1
    vault.load()
    try:
        vault.unlock(getpass.getpass("主密码："))
    except Exception:
        print("主密码不对")
        return 1
    added = 0
    with open(args["file"], newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            low = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            title = low.get("title") or low.get("名称") or low.get("name") or ""
            account = (low.get("username") or low.get("account") or low.get("账号")
                       or low.get("登录名") or "")
            password = low.get("password") or low.get("密码") or ""
            url = low.get("url") or low.get("网址") or low.get("login_uri") or ""
            otp_secret = low.get("totp") or low.get("otp") or ""
            if not (title or url):
                continue
            targets = []
            host = norm_host(url)
            if host:
                targets.append({"type": "domain", "value": host})
            vault.data["entries"].append({
                "id": uuid.uuid4().hex[:12],
                "title": title or (host or "未命名"),
                "template": "login",
                "account": account,
                "password": password,
                "totp": otp_secret,
                "url": url,
                "targets": targets,
                "excludes": [],
                "fields": [],
                "tags": [],
                "notes": "",
                "fav": False,
                "created": fmt.now_iso(),
                "updated": fmt.now_iso(),
                "lastUsed": None,
                "deletedAt": None,
                "history": [],
                "fillPolicy": "auto",
                "lastFill": None,
            })
            added += 1
    vault.save()
    print(f"✓ 导入 {added} 条（{vault.path}）")
    return 0


# ---------- 走服务的命令 ----------

def cmd_hello(args) -> int:
    _print(Client(args["home"]).call("hello"), args["json"])
    return 0


def cmd_status(args) -> int:
    _print(Client(args["home"]).call("status"), args["json"])
    return 0


def cmd_resolve(args) -> int:
    _print(Client(args["home"]).call("resolve", target=_target(args),
                                     purpose=args.get("purpose") or ""), args["json"])
    return 0


def cmd_fill(args) -> int:
    result = Client(args["home"]).fill(_target(args), identity=args.get("identity"),
                                       purpose=args.get("purpose") or "",
                                       with_otp=args.get("otp", False),
                                       submit=not args.get("no_submit", False))
    _print(result, args["json"])
    return 0 if result.get("ok") else 2


def cmd_otp(args) -> int:
    result = Client(args["home"]).otp(_target(args), identity=args.get("identity"))
    if args["json"]:
        _print(result, True)
    elif result.get("ok"):
        print(f"{result.get('code')}　（{result.get('remaining')} 秒后失效）")
    else:
        _print(result)
    return 0 if result.get("ok") else 2


def cmd_audit(args) -> int:
    _print(Client(args["home"]).call("audit", limit=args.get("limit", 30)), args["json"])
    return 0


def cmd_pause(args) -> int:
    _print(Client(args["home"]).call("pause", on=args["on"]), args["json"])
    return 0


def cmd_lock(args) -> int:
    _print(Client(args["home"]).call("lock"), args["json"])
    return 0


def cmd_unlock(args) -> int:
    _print(Client(args["home"]).call("unlock", master=getpass.getpass("主密码：")), args["json"])
    return 0


def _vault_path(home: str | None, name: str = "vault.pvault") -> str:
    """--home 既接受数据目录也接受库文件，统一成库文件路径。

    无人值守场景下脚本和巧手都是机器拼路径，容易把目录当文件传；
    这里两种都吃，免得只报一句 NO_VAULT 让人猜。
    """
    p = os.path.abspath(home or default_home())
    if os.path.isdir(p):
        return os.path.join(p, name)
    return p


def _load_env(path: str):
    """尽力读出磁盘信封（不需要主密码）；读不到返回 None。"""
    from .vault import Vault
    v = Vault(path)
    try:
        v.load()
    except Exception:
        return None
    return v


def cmd_host_unlock(args) -> int:
    """托管解锁：给巧手无人值守用。开关都要主密码，只有本人能改。

    status 直接读磁盘封包：无人值守时没人会去 `pwm serve`，
    走本地服务查状态必然报「找不到 token」，那是假故障。
    """
    home = os.path.abspath(args["home"] or default_home())
    act = args["action"]
    if act == "status":
        from . import host_unlock
        v = _load_env(_vault_path(home))
        _print(host_unlock.status(home, (v.env if v else None)), args["json"])
        return 0
    params = {"action": act}
    if act == "enable":
        params["master"] = getpass.getpass("主密码（确认开托管解锁）：")
    _print(Client(home).call("hostunlock", **params), args["json"])
    return 0


def cmd_keyhost(args) -> int:
    """巧手服务持钥：查状态 / 交出密钥 / 撤销。

    enroll 要求库已解锁（先 `pwm unlock`），不在这里再问主密码。
    """
    from . import keyhost
    path = _vault_path(args["home"])
    v = _load_env(path)
    vid = str(((v.env if v else None) or {}).get("vaultId") or "")
    if not vid:
        _print({"ok": False, "code": "NO_VAULT",
                "msg": f"读不到库信封：{path}（--home 可给数据目录或库文件）"},
               args["json"])
        return 1
    act = args["action"]
    if act == "status":
        _print(keyhost.status(vid), args["json"])
        return 0
    if act == "probe":
        from . import discover

        _print(discover.probe(), args["json"])
        return 0
    if act in ("link", "unlink"):
        from . import link as _link

        home = os.path.abspath(args["home"] or default_home())
        if act == "unlink":
            _print(_link.unlink(home, (v.env if v else None) or {}), args["json"])
            return 0
        from .vault import Vault

        vv = Vault(path)
        vv.load()
        if vv.key is None:
            vv.unlock(getpass.getpass("主密码（联动前先开库）："))
        _print(_link.link(home, vv.env or {}, bytes(vv.key or b"")), args["json"])
        return 0
    if act == "enroll":
        from .vault import Vault
        vv = Vault(path)
        vv.load()
        if vv.key is None:
            vv.unlock(getpass.getpass("主密码（交钥匙给巧手服务）："))
        _print(keyhost.enroll(vid, bytes(vv.key)), args["json"])
        return 0
    if act == "revoke":
        _print(keyhost.revoke(vid), args["json"])
        return 0
    _print({"ok": False, "msg": f"未知动作：{act}"}, args["json"])
    return 1


# ---------- 参数 ----------

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--home", help="数据目录（默认 %%LOCALAPPDATA%%\\PwmVault）")
    common.add_argument("--json", action="store_true", help="输出 JSON")

    parser = argparse.ArgumentParser(prog="pwm", description="密码本命令行（给巧手和脚本用）")
    parser.add_argument("--home", dest="_home", help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("serve", parents=[common], help="起本地服务")
    p.add_argument("--port", type=int, default=47851)
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("init", parents=[common], help="建库")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("import-csv", parents=[common], help="把表格文件导进服务端的库")
    p.add_argument("file")
    p.set_defaults(func=cmd_import_csv)

    p = sub.add_parser("hello", parents=[common], help="探活")
    p.set_defaults(func=cmd_hello)

    p = sub.add_parser("status", parents=[common], help="看服务和库的状态")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("resolve", parents=[common], help="这个目标下有哪些身份（不含密码）")
    p.add_argument("--target")
    p.add_argument("--exe")
    p.add_argument("--window")
    p.add_argument("--purpose", default="")
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("fill", parents=[common], help="往当前前台窗口里填一次")
    p.add_argument("--target")
    p.add_argument("--exe")
    p.add_argument("--window")
    p.add_argument("--identity", help="身份名称或 id；不给就按上下文定")
    p.add_argument("--purpose", default="")
    p.add_argument("--otp", action="store_true", help="连动态码一起填")
    p.add_argument("--no-submit", action="store_true", help="填完不按回车")
    p.set_defaults(func=cmd_fill)

    p = sub.add_parser("otp", parents=[common], help="取一次动态码（30 秒、单次）")
    p.add_argument("--target")
    p.add_argument("--exe")
    p.add_argument("--window")
    p.add_argument("--identity")
    p.set_defaults(func=cmd_otp)

    p = sub.add_parser("audit", parents=[common], help="看审计")
    p.add_argument("--limit", type=int, default=30)
    p.set_defaults(func=cmd_audit)

    p = sub.add_parser("pause", parents=[common], help="急停：暂停自动填")
    p.set_defaults(func=cmd_pause, on=True)

    p = sub.add_parser("resume", parents=[common], help="恢复自动填")
    p.set_defaults(func=cmd_pause, on=False)

    p = sub.add_parser("lock", parents=[common], help="锁库")
    p.set_defaults(func=cmd_lock)

    p = sub.add_parser("unlock", parents=[common], help="解锁（会提示输主密码）")
    p.set_defaults(func=cmd_unlock)

    p = sub.add_parser("host-unlock", parents=[common],
                       help="托管解锁：让巧手无人值守时自动打开库")
    p.add_argument("action", choices=["status", "enable", "disable"])
    p.set_defaults(func=cmd_host_unlock)

    p = sub.add_parser("keyhost", parents=[common],
                       help="巧手服务持钥：查状态 / 交钥匙 / 撤销 / 一键联动")
    p.add_argument("action",
                   choices=["status", "enroll", "revoke", "probe", "link", "unlink"])
    p.set_defaults(func=cmd_keyhost)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    ns = parser.parse_args(argv)
    args = vars(ns)
    if args.get("_home") and not args.get("home"):
        args["home"] = args["_home"]
    args.setdefault("json", False)
    try:
        return args["func"](args) or 0
    except ClientError as exc:
        print(f"✗ {exc}")
        return 3
    except ConnectionRefusedError:
        print("✗ 服务没在跑，先 `pwm serve`")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
