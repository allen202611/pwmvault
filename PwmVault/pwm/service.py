"""vaultd：本地服务。只绑 127.0.0.1，只认 token，一行一个 JSON。

调用方（巧手 / Agent / CLI）能做的事只有：查身份清单、换一张一次性票据、触发一次填充、要一次动态码。
拿不到任何密码。要不到任何"读明文"的接口。
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import shutil
import sys
import time
from typing import Optional

from . import autotype as autotype_mod
from . import host_unlock as host_unlock_mod
from . import inject as inject_mod
from . import matcher, totp
from .audit import AuditLog
from .policy import Policy, _digest
from .tickets import TicketStore
from .vault import Vault

VERSION = "0.2.0"
MAX_LINE = 64 * 1024

RESULT = {"ok": "ok", "partial": "partial", "need_human": "need_human",
          "denied": "denied", "error": "error"}


def default_home() -> str:
    env = os.environ.get("PWM_HOME")
    if env:
        return env
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "PwmVault")
    return os.path.expanduser("~/.pwm")


def public_entry(entry: dict) -> dict:
    """对外可见的身份信息：没有任何秘密字段。"""
    return {
        "id": entry.get("id"),
        "label": entry.get("title") or "(未命名)",
        "account": entry.get("account") or "",
        "template": entry.get("template") or "login",
        "targets": entry.get("targets") or [],
        "excludes": entry.get("excludes") or [],
        "hasOtp": bool(entry.get("totp")),
        "fav": bool(entry.get("fav")),
        "lastUsed": entry.get("lastUsed") or entry.get("lastUsedAt"),
        "tags": entry.get("tags") or [],
    }


class Service:
    def __init__(self, home: Optional[str] = None):
        self.home = os.path.abspath(home or default_home())
        os.makedirs(self.home, exist_ok=True)
        self.run_dir = os.path.join(self.home, "run")
        os.makedirs(self.run_dir, exist_ok=True)

        self.config = self._load_config()
        self.vault = Vault(os.path.join(self._data_dir(), "vault.pvault"))
        self.tickets = TicketStore()
        self.policy = Policy(os.path.join(self.home, "subjects.json"))
        self.audit = AuditLog(os.path.join(self.home, "logs", "audit.jsonl"))
        self.injector = inject_mod.make_injector()
        self.strikes = autotype_mod.StrikeBook()
        self.paused = os.path.exists(os.path.join(self.run_dir, "pause.flag"))
        self.token = self._ensure_token()
        self.server: Optional[asyncio.AbstractServer] = None
        self.port = 0
        self._host_unlocked = False
        self._host_source: str = ""

    # ---------- 配置 ----------

    def _load_config(self) -> dict:
        path = os.path.join(self.home, "config.json")
        cfg = {"dataDir": None, "port": 47851,
               "sync": {"provider": "none", "enabled": False,
                        "webdav": {"url": "", "username": ""},
                        "object": {"endpoint": "", "bucket": ""}}}
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    cfg.update(json.load(fh))
            except (OSError, ValueError):
                pass
        return cfg

    def _save_config(self) -> None:
        path = os.path.join(self.home, "config.json")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.config, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, path)

    def _data_dir(self) -> str:
        return self.config.get("dataDir") or self.home

    # ---------- 启动 ----------

    def _ensure_token(self) -> str:
        path = os.path.join(self.run_dir, "token")
        token = ""
        if os.path.exists(path):
            token = open(path, "r", encoding="utf-8").read().strip()
        if not token:
            token = secrets.token_urlsafe(24)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(token)
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        # 首次运行时把这个 token 绑给默认主体
        if not (self.policy.subject("qiaoshou") or {}).get("tokenHash"):
            self.policy.data.setdefault("subjects", [])
            if not self.policy.subject("qiaoshou"):
                self.policy.data["subjects"].append(
                    {"name": "qiaoshou", "tokenHash": _digest(token), "targets": ["*"],
                     "ratePerHour": 20, "allowOtp": True, "allowQuiet": False})
            else:
                self.policy.subject("qiaoshou")["tokenHash"] = _digest(token)
            self.policy.save()
        return token

    async def start(self, host: str = "127.0.0.1", port: int = 47851) -> int:
        self.try_host_unlock()
        self.server = await asyncio.start_server(self._handle, host, port)
        self.port = self.server.sockets[0].getsockname()[1]
        with open(os.path.join(self.run_dir, "port"), "w", encoding="utf-8") as fh:
            fh.write(str(self.port))
        self._autolock_task = asyncio.create_task(self._autolock())
        return self.port

    # ---------- 托管解锁（给巧手无人值守用） ----------

    def _host_cfg(self) -> dict:
        cfg = self.config.setdefault("hostUnlock", {})
        cfg.setdefault("enabled", False)
        cfg.setdefault("keepUnlocked", True)      # 托管模式下不做闲置自动锁定
        cfg.setdefault("backend", "auto")         # auto = 先巧手服务，再本机封包
        return cfg

    def _vault_id(self) -> str:
        return str((self.vault.env or {}).get("vaultId") or "")

    def enroll_keyhost(self) -> dict:
        """把库密钥交给巧手服务保管（要求已解锁；服务不在就明说）。"""
        from . import keyhost
        if not self.vault.unlocked:
            return {"ok": False, "code": "LOCKED", "msg": "先解锁再交给服务保管"}
        key = getattr(self.vault, "key", None)
        if not key:
            return {"ok": False, "code": "NO_KEY"}
        res = keyhost.enroll(self._vault_id(), bytes(key), self._host_cfg().get("service"))
        self.audit.write("system", "host-unlock-enroll",
                         "ok" if res.get("ok") else "denied",
                         detail=str(res.get("code") or ""))
        return res

    def try_host_unlock(self) -> str:
        """开机即自动打开库。返回 'ok' / 'disabled' / 'no-vault' / 失败原因。"""
        cfg = self._host_cfg()
        if not cfg.get("enabled"):
            return "disabled"
        if not self.vault.exists:
            return "no-vault"
        try:
            if self.vault.env is None:
                self.vault.load()
        except Exception as exc:                              # noqa: BLE001
            self.audit.write("system", "host-unlock", "error", detail=exc.__class__.__name__)
            return "信封读不了"

        backend = str(cfg.get("backend") or "auto")
        if backend in ("auto", "service"):
            from . import keyhost
            got, key_s, why_s = keyhost.unlock(self._vault_id(), cfg.get("service"))
            if got and key_s is not None:
                try:
                    self.vault.unlock_with_key(key_s)
                except Exception as exc:                      # noqa: BLE001
                    self.audit.write("system", "host-unlock", "error",
                                     detail=f"service:{exc.__class__.__name__}")
                else:
                    self._host_unlocked = True
                    self._host_source = "service"
                    self.audit.write("system", "host-unlock", "ok",
                                     detail="巧手服务持钥解锁")
                    return "ok"
            else:
                self._host_source = "service-miss"
                self.audit.write("system", "host-unlock", "denied",
                                 detail=f"service:{why_s}")
                if backend == "service":
                    return f"巧手服务没给钥匙（{why_s}）"

        key, why = host_unlock_mod.unseal(self._data_dir(), self.vault.env or {})
        if key is None:
            self.audit.write("system", "host-unlock", "denied", detail=why)
            return why
        try:
            self.vault.unlock_with_key(key)
        except Exception as exc:                              # noqa: BLE001
            self.audit.write("system", "host-unlock", "error", detail=exc.__class__.__name__)
            return "密钥对不上当前信封"
        self._host_unlocked = True
        self._host_source = "local"
        self.audit.write("system", "host-unlock", "ok", detail="托管解锁成功（本机封包）")
        return "ok"

    def _drop_host_unlock(self) -> None:
        self._host_unlocked = False
        self._host_source = ""

    async def _autolock(self) -> None:
        while True:
            await asyncio.sleep(5)
            if self._host_unlocked and self._host_cfg().get("keepUnlocked", True):
                continue          # 托管模式：库要一直开着，巧手半夜才叫得动
            if self.vault.should_autolock():
                self.vault.lock()
                self._drop_host_unlock()
                self.audit.write("system", "autolock", "ok", detail="闲置自动锁定")

    # ---------- 网络 ----------

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await asyncio.wait_for(reader.read(8), timeout=15)
            if head.startswith((b"POST", b"GET", b"OPTIONS", b"HEAD")):
                await self._handle_http(head, reader, writer)
                return
            line = head + await reader.readline()
            if not line:
                return
            if len(line) > MAX_LINE:
                await self._send(writer, {"ok": False, "error": "请求太大"})
                return
            try:
                request = json.loads(line.decode("utf-8"))
            except json.JSONDecodeError:
                await self._send(writer, {"ok": False, "error": "请求不是合法 JSON"})
                return
            response = self.dispatch(request)
            await self._send(writer, response)
        except (asyncio.TimeoutError, ConnectionError):
            pass
        finally:
            try:
                writer.close()
            except Exception:
                pass

    async def _handle_http(self, head: bytes, reader, writer) -> None:
        """最小的 HTTP 通道：网页版用 fetch 调 /rpc。只认本机页面，跨域只放行带 token 的调用。"""
        try:
            rest = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError):
            writer.write(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
            return
        raw = head + rest
        header_text = raw.split(b"\r\n\r\n")[0].decode("latin-1")
        lines = header_text.split("\r\n")
        method = lines[0].split(" ")[0] if lines else "GET"
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        length = int(headers.get("content-length") or 0)
        body = b""
        if length:
            body = await reader.readexactly(length)
        cors = ("Access-Control-Allow-Origin: *\r\n"
                "Access-Control-Allow-Headers: content-type\r\n"
                "Access-Control-Allow-Methods: POST, OPTIONS\r\n")
        if method == "OPTIONS":
            writer.write(("HTTP/1.1 204 No Content\r\n" + cors + "Content-Length: 0\r\n\r\n").encode())
            await writer.drain()
            return
        if method != "POST":
            payload = {"ok": True, "service": "pwm", "version": VERSION}
        else:
            try:
                payload = self.dispatch(json.loads(body.decode("utf-8") or "{}"))
            except (ValueError, UnicodeDecodeError):
                payload = {"ok": False, "error": "请求不是合法 JSON"}
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        writer.write(("HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\n"
                      + cors + f"Content-Length: {len(data)}\r\n\r\n").encode() + data)
        await writer.drain()

    async def _send(self, writer: asyncio.StreamWriter, payload: dict) -> None:
        writer.write((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
        await writer.drain()

    # ---------- 方法分发 ----------

    def dispatch(self, request: dict) -> dict:
        method = str(request.get("method") or "")
        params = request.get("params") or {}
        token = str(request.get("token") or "")

        if method == "hello":
            return self._hello()

        subject = self.policy.subject_by_token(token)
        if subject is None:
            self.audit.write("unknown", method, "denied", detail="token 不对")
            return {"ok": False, "error": "认证失败"}

        handler = getattr(self, f"_m_{method}", None)
        if handler is None:
            return {"ok": False, "error": f"没有这个方法：{method}"}
        try:
            return handler(subject, params)
        except Exception as exc:                                   # noqa: BLE001
            self.audit.write(subject["name"], method, "error", detail=exc.__class__.__name__)
            return {"ok": False, "error": "内部错误"}

    def _hello(self) -> dict:
        state = "missing"
        if self.vault.exists:
            state = "unlocked" if self.vault.unlocked else "locked"
        cfg = self._host_cfg()
        seal = host_unlock_mod.status(self._data_dir(), self.vault.env or {})
        return {"ok": True, "version": VERSION, "vault": state,
                "paused": self.paused, "platform": sys.platform,
                "hostUnlock": {"enabled": bool(cfg.get("enabled")),
                               "sealed": bool(seal.get("present")),
                               "stale": bool(seal.get("stale")),
                               "active": bool(self._host_unlocked),
                               "source": self._host_source}}

    # --- 托管解锁：人用主密码开关它，巧手只享受结果 ---

    def _m_hostunlock(self, subject: dict, params: dict) -> dict:
        action = str(params.get("action") or "status")
        cfg = self._host_cfg()
        seal = host_unlock_mod.status(self._data_dir(), self.vault.env or {})

        if action == "status":
            return {"ok": True, "enabled": bool(cfg.get("enabled")), **seal,
                    "active": bool(self._host_unlocked)}

        if action == "enable":
            master = str(params.get("master") or "")
            if not master:
                return {"ok": False, "error": "开托管解锁要重新输一次主密码", "result": "need_master"}
            if not self.vault.exists:
                return {"ok": False, "error": "还没有库"}
            if not self.vault.unlocked:
                try:
                    self.vault.unlock(master)
                except Exception:                             # noqa: BLE001
                    return {"ok": False, "error": "主密码不对", "result": "need_master"}
            elif not self.vault.verify_master(master):
                return {"ok": False, "error": "主密码不对", "result": "need_master"}
            rec = host_unlock_mod.seal(self._data_dir(), self.vault.env or {}, self.vault.key or b"")
            cfg["enabled"] = True
            self._save_config()
            self.audit.write(subject["name"], "host-unlock-enable", "ok",
                             detail=f"封包 {rec.get('createdAt') or ''}")
            # 顺手交给巧手服务保管：服务不在就只留本机封包，绝不因为这一步失败而整体失败
            svc = self.enroll_keyhost()
            return {"ok": True, "enabled": True,
                    "service": {"ok": bool(svc.get("ok")),
                                "code": str(svc.get("code") or "")},
                    **host_unlock_mod.status(self._data_dir(), self.vault.env or {})}

        if action == "disable":
            host_unlock_mod.revoke(self._data_dir())
            from . import keyhost
            keyhost.revoke(self._vault_id(), cfg.get("service"))
            cfg["enabled"] = False
            self._save_config()
            self._drop_host_unlock()
            self.audit.write(subject["name"], "host-unlock-disable", "ok", detail="已撤销托管封包")
            return {"ok": True, "enabled": False}

        return {"ok": False, "error": f"不认识的动作：{action}"}


    # --- 读身份清单（不含秘密） ---

    def _m_list(self, subject: dict, params: dict) -> dict:
        if not self.vault.unlocked:
            return {"ok": False, "error": "库已锁定", "result": "denied"}
        return {"ok": True, "identities": [public_entry(e) for e in self.vault.entries()]}

    def _m_resolve(self, subject: dict, params: dict) -> dict:
        if not self.vault.unlocked:
            return {"ok": False, "error": "库已锁定", "result": "denied"}
        target = params.get("target") or {}
        result = matcher.resolve(self.vault.entries(), target)
        self.audit.write(subject["name"], "resolve", "ok",
                         target=str(target.get("value") or ""),
                         purpose=str(params.get("purpose") or ""),
                         detail=result.get("why", ""))
        return {"ok": True, **result}

    # --- 票据 ---

    def _m_ticket(self, subject: dict, params: dict) -> dict:
        if not self.vault.unlocked:
            return {"ok": False, "error": "库已锁定", "result": "denied"}
        identity_id = str(params.get("identityId") or "")
        entry = self.vault.get(identity_id)
        if entry is None or entry.get("deletedAt"):
            return {"ok": False, "error": "没有这个身份", "result": "denied"}
        target = params.get("target") or {}
        if target and not self.policy.target_allowed(subject, target):
            self.audit.write(subject["name"], "ticket", "denied",
                             target=str(target.get("value") or ""), identity=entry.get("title", ""),
                             detail="目标不在白名单")
            return {"ok": False, "error": "这个主体无权操作该目标", "result": "denied"}
        if self.policy.is_frozen(identity_id):
            return {"ok": False, "error": "这个身份短时间内被反复请求，需要主密码解冻",
                    "result": "need_master"}
        ttl = float(params.get("ttl") or 60)
        # 没显式指定就绑"换票这一刻的前台窗口"：填的时候必须在同一个窗口里发生
        bind = params.get("bind") or self.injector.foreground() or {}
        ticket = self.tickets.issue(identity_id, target, str(params.get("purpose") or ""),
                                    subject["name"], ttl=ttl, bind=bind)
        return {"ok": True, "ticket": ticket.value, "exp": int(ticket.expires_at), "uses": 1}

    # --- 填充 ---

    def _m_fill(self, subject: dict, params: dict) -> dict:
        value = str(params.get("ticket") or "")
        ticket, err = self.tickets.burn(value, subject["name"])
        if ticket is None:
            self.audit.write(subject["name"], "fill", "denied", detail=err)
            return {"ok": False, "result": "denied", "error": err}

        if not self.vault.unlocked:
            return {"ok": False, "result": "denied", "error": "库已锁定"}
        entry = self.vault.get(ticket.identity_id)
        if entry is None or entry.get("deletedAt"):
            return {"ok": False, "result": "denied", "error": "身份不存在"}

        label = entry.get("title") or ""
        if (entry.get("template") or "login") == "note":
            self.audit.write(subject["name"], "fill", "denied", identity=label,
                             detail="机密笔记不参与填充")
            return {"ok": False, "result": "denied", "error": "这一条是机密笔记，不能自动填"}
        if self.paused:
            self.audit.write(subject["name"], "fill", "denied", identity=label, detail="填充已暂停")
            return {"ok": False, "result": "denied", "error": "自动填已暂停（急停开关）"}

        if self.policy.is_frozen(ticket.identity_id):
            return {"ok": False, "result": "need_master", "error": "需要主密码解冻这个身份"}

        sub = self.policy.subject(subject["name"]) or {}
        if self.policy.in_quiet_hours() and not sub.get("allowQuiet"):
            self.audit.write(subject["name"], "fill", "denied", identity=label, detail="静默时段")
            return {"ok": False, "result": "denied", "error": "现在是静默时段，自动填已关闭"}

        if not self.policy.rate_ok(subject["name"]):
            self.audit.write(subject["name"], "fill", "denied", identity=label, detail="超频")
            return {"ok": False, "result": "denied", "error": "调用太频繁，先歇一会儿"}

        # 绑定核对：票据指定的窗口必须就是现在的前台窗口
        fg = self.injector.foreground()
        want = ticket.bind or params.get("bind") or {}
        if want.get("hwnd") or want.get("pid"):
            if fg is None:
                return {"ok": False, "result": "denied", "error": "拿不到前台窗口"}
            for key in ("hwnd", "pid"):
                if want.get(key) and fg.get(key) and int(want[key]) != int(fg[key]):
                    self.audit.write(subject["name"], "fill", "denied", identity=label,
                                     detail="前台窗口不符")
                    return {"ok": False, "result": "denied", "error": "前台窗口和票据绑定的不是同一个"}

        if self.policy.note_identity_request(ticket.identity_id):
            self.audit.write(subject["name"], "fill", "frozen", identity=label,
                             detail="同一身份高频请求，已冻结")
            return {"ok": False, "result": "need_master", "error": "这个身份被反复请求，已冻结，需要主密码解冻"}

        otp_code = ""
        if entry.get("totp") and params.get("withOtp"):
            otp_code = totp.code_at(entry.get("totp") or "")

        payload = {
            "account": entry.get("account") or "",
            "password": entry.get("password") or "",
            "otp": otp_code,
            "submit": bool(params.get("submit", True)),
            "bind": dict(fg or {}),
        }
        outcome = inject_mod.run_ladder(self.injector, payload, entry.get("fillPolicy") or "auto",
                                       click=params.get("click"))

        entry["lastFill"] = {"level": outcome["level"], "at": _now(), "ok": outcome["ok"]}
        entry["lastUsed"] = _now()
        self.vault.save()

        self.audit.write(subject["name"], "fill", "ok" if outcome["ok"] else "error",
                         target=str((ticket.target or {}).get("value") or ""),
                         identity=label, purpose=ticket.purpose, level=outcome["level"],
                         detail=outcome["detail"])
        if outcome["ok"]:
            return {"ok": True, "result": "ok", "level": outcome["level"], "detail": outcome["detail"]}
        return {"ok": False, "result": "error", "level": None,
                "error": "自动填没成功", "detail": outcome["detail"], "tried": outcome["tried"]}

    # --- 自动打字 ---

    def _m_autotype(self, subject: dict, params: dict) -> dict:
        ticket, err = self.tickets.burn(str(params.get("ticket") or ""), subject["name"])
        if ticket is None:
            self.audit.write(subject["name"], "autotype", "denied", detail=err)
            return {"ok": False, "code": "DENIED", "detail": err}
        if not self.vault.unlocked:
            return {"ok": False, "code": "DENIED", "detail": "库已锁定"}
        entry = self.vault.get(ticket.identity_id)
        if entry is None or entry.get("deletedAt"):
            return {"ok": False, "code": "DENIED", "detail": "这条记录不见了"}
        label = entry.get("title") or ""
        if (entry.get("template") or "login") == "note":
            self.audit.write(subject["name"], "autotype", "denied", identity=label,
                             detail="机密笔记不参与自动登录")
            return {"ok": False, "code": "DENIED", "detail": "机密笔记没有账号密码"}
        if self.paused:
            self.audit.write(subject["name"], "autotype", "denied", identity=label, detail="已暂停")
            return {"ok": False, "code": "PAUSED", "detail": "自动打字已暂停"}
        if self.policy.is_frozen(ticket.identity_id):
            return {"ok": False, "code": "FROZEN", "detail": "这个身份需要主密码解冻"}
        sub = self.policy.subject(subject["name"]) or {}
        if self.policy.in_quiet_hours() and not sub.get("allowQuiet"):
            self.audit.write(subject["name"], "autotype", "denied", identity=label, detail="静默时段")
            return {"ok": False, "code": "QUIET", "detail": "现在是静默时段"}
        if not self.policy.rate_ok(subject["name"]):
            self.audit.write(subject["name"], "autotype", "denied", identity=label, detail="超频")
            return {"ok": False, "code": "RATE", "detail": "调用太频繁，先歇一会儿"}
        if self.strikes.blocked(ticket.identity_id):
            self.audit.write(subject["name"], "autotype", "denied", identity=label, detail="连续失败三次")
            return {"ok": False, "code": "BLOCKED", "detail": "这条已连续失败三次，先别自动打字了"}
        # 自动打字是人手点「打开」触发的，不算 Agent 高频抓取，不套「3 次就冻结」那套；
        # 防手滑靠下面的连续失败计数（三次停手）。

        before = None
        if params.get("beforeTitle") or int(params.get("beforeHwnd") or 0):
            before = {"title": str(params.get("beforeTitle") or "")}
            if int(params.get("beforeHwnd") or 0):
                before["hwnd"] = int(params.get("beforeHwnd") or 0)
        result = autotype_mod.run(
            self.injector,
            entry.get("account") or "", entry.get("password") or "",
            wait_ms=int(params.get("waitMs") or 8000),
            submit=bool(params.get("submit", True)),
            strikes=self.strikes, identity_id=ticket.identity_id,
            before=before,
        )
        entry["lastFill"] = {"level": 1 if result.get("ok") else None, "at": _now(),
                             "ok": bool(result.get("ok")), "code": result.get("code")}
        entry["lastUsed"] = _now()
        self.vault.save()
        self.audit.write(subject["name"], "autotype", "ok" if result.get("ok") else "error",
                         target=str((ticket.target or {}).get("value") or ""),
                         identity=label, purpose=ticket.purpose,
                         detail=str(result.get("code") or "") + " " + str(result.get("detail") or ""))
        return {"ok": bool(result.get("ok")), "code": result.get("code") or "",
                "detail": result.get("detail") or "",
                "result": "ok" if result.get("ok") else "error",
                "error": "" if result.get("ok") else "没有自动登录成功"}

    # --- 存放与备份 ---

    def _sync_state(self) -> dict:
        conflict = self.vault.external_change()
        parked = None
        if conflict:
            parked = self.vault.park_conflict()
        meta = self.vault._read_meta() if os.path.exists(self.vault.path) else {}
        cfg_sync = self.config.get("sync") or {}
        return {
            "ok": True,
            "dataDir": self._data_dir(),
            "defaultDir": self.home,
            "vaultPath": self.vault.path,
            "exists": os.path.exists(self.vault.path),
            "version": meta.get("version"),
            "savedAt": meta.get("savedAt"),
            "backupDir": self.vault.backup_dir,
            "externalChange": conflict,
            "conflictCopy": parked,
            "sync": {"provider": cfg_sync.get("provider") or "none",
                     "enabled": bool(cfg_sync.get("enabled")),
                     "implemented": False},
        }

    def _m_sync(self, subject: dict, params: dict) -> dict:
        return self._sync_state()

    def _m_set_data_dir(self, subject: dict, params: dict) -> dict:
        raw = str(params.get("path") or "").strip()
        if not raw:
            return {"ok": False, "error": "请给一个文件夹"}
        path = os.path.abspath(os.path.expanduser(raw))
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as exc:
            return {"ok": False, "error": f"这个文件夹用不了：{exc.strerror or exc}"}
        if not os.access(path, os.W_OK):
            return {"ok": False, "error": "这个文件夹不能写"}
        dest = os.path.join(path, "vault.pvault")
        if bool(params.get("copy", True)) and os.path.exists(self.vault.path) and not os.path.exists(dest):
            shutil.copy2(self.vault.path, dest)
            if os.path.exists(self.vault.meta_path):
                shutil.copy2(self.vault.meta_path, dest + ".meta.json")
        self.config["dataDir"] = path
        self._save_config()
        self.vault = Vault(dest)   # 换了目录就重新开库，界面会提示再输一次主密码
        self.audit.write(subject["name"], "config", "ok", detail=f"数据目录改为 {path}")
        state = self._sync_state()
        state["needReopen"] = True
        return state

    def _m_adopt(self, subject: dict, params: dict) -> dict:
        keep = str(params.get("keep") or "")
        if keep not in ("disk", "memory"):
            return {"ok": False, "error": "要说明留哪一份"}
        if not self.vault.unlocked:
            return {"ok": False, "error": "先解锁"}
        if keep == "disk":
            if self.vault.reload_disk():
                self.audit.write(subject["name"], "sync", "ok", detail="冲突处理：采用磁盘那份")
                return dict(self._sync_state(), adopted="disk")
            return {"ok": False, "error": "磁盘那份打不开（可能用了别的主密码），先备份再处理"}
        parked = self.vault.park_conflict()
        self.vault.save()
        self.audit.write(subject["name"], "sync", "ok", detail="冲突处理：用当前这份覆盖，旧的一份已留档")
        return dict(self._sync_state(), adopted="memory", conflictCopy=parked)

    # --- 动态码 ---

    def _m_otp(self, subject: dict, params: dict) -> dict:
        sub = self.policy.subject(subject["name"]) or {}
        if not sub.get("allowOtp", True):
            return {"ok": False, "result": "denied", "error": "这个主体没有动态码权限"}
        ticket, err = self.tickets.burn(str(params.get("ticket") or ""), subject["name"])
        if ticket is None:
            self.audit.write(subject["name"], "otp", "denied", detail=err)
            return {"ok": False, "result": "denied", "error": err}
        entry = self.vault.get(ticket.identity_id)
        if entry is None or not entry.get("totp"):
            return {"ok": False, "result": "error", "error": "这个身份没有配动态码"}
        code = totp.code_at(entry.get("totp") or "")
        if not code:
            return {"ok": False, "result": "error", "error": "动态码种子无效"}
        self.audit.write(subject["name"], "otp", "ok", identity=entry.get("title") or "",
                         purpose=ticket.purpose, detail="一次性，30 秒")
        return {"ok": True, "code": code, "remaining": totp.remaining()}

    # --- 状态 / 审计 ---

    def _m_status(self, subject: dict, params: dict) -> dict:
        return {
            "ok": True,
            "vault": "unlocked" if self.vault.unlocked else ("locked" if self.vault.exists else "missing"),
            "paused": self.paused,
            "idleSeconds": int(self.vault.idle_seconds()) if self.vault.unlocked else None,
            "count": len(self.vault.entries()) if self.vault.unlocked else None,
            "quiet": self.policy.in_quiet_hours(),
        }

    def _m_audit(self, subject: dict, params: dict) -> dict:
        return {"ok": True, "rows": self.audit.tail(int(params.get("limit") or 50),
                                                    str(params.get("since") or ""))}

    def _m_lock(self, subject: dict, params: dict) -> dict:
        self.vault.lock()
        self.audit.write(subject["name"], "lock", "ok")
        return {"ok": True}

    def _m_unlock(self, subject: dict, params: dict) -> dict:
        master = str(params.get("master") or "")
        try:
            self.vault.load()
            self.vault.unlock(master)
        except Exception:
            self.audit.write(subject["name"], "unlock", "denied", detail="主密码不对")
            return {"ok": False, "error": "主密码不对"}
        self.audit.write(subject["name"], "unlock", "ok")
        return {"ok": True}

    def _m_unfreeze(self, subject: dict, params: dict) -> dict:
        identity_id = str(params.get("identityId") or "")
        if not self.vault.verify_master(str(params.get("master") or "")):
            return {"ok": False, "error": "主密码不对", "result": "denied"}
        self.policy.unfreeze(identity_id)
        self.audit.write(subject["name"], "unfreeze", "ok", identity=identity_id)
        return {"ok": True}

    def _m_pause(self, subject: dict, params: dict) -> dict:
        self.paused = bool(params.get("on", True))
        flag = os.path.join(self.run_dir, "pause.flag")
        if self.paused:
            open(flag, "w").close()
        elif os.path.exists(flag):
            os.remove(flag)
        self.audit.write(subject["name"], "pause", "ok", detail="暂停" if self.paused else "恢复")
        return {"ok": True, "paused": self.paused}


def _now() -> str:
    from .format import now_iso
    return now_iso()
