"""客户端：一条连接、一行 JSON、一个回复。"""
from __future__ import annotations

import json
import os
import socket
from typing import Any, Optional

from .service import default_home


class ClientError(RuntimeError):
    pass


class Client:
    def __init__(self, home: Optional[str] = None, token: Optional[str] = None):
        self.home = os.path.abspath(home or default_home())
        self._token = token
        self._port: Optional[int] = None

    # ---------- 环境 ----------

    @property
    def port(self) -> int:
        if self._port:
            return self._port
        path = os.path.join(self.home, "run", "port")
        if not os.path.exists(path):
            raise ClientError("服务没在跑：找不到 run/port")
        try:
            self._port = int(open(path, encoding="utf-8").read().strip())
        except ValueError as exc:
            raise ClientError("run/port 内容不对") from exc
        return self._port

    @property
    def token(self) -> str:
        if self._token:
            return self._token
        path = os.path.join(self.home, "run", "token")
        if not os.path.exists(path):
            raise ClientError("找不到 token，服务可能没启动过")
        self._token = open(path, encoding="utf-8").read().strip()
        return self._token

    # ---------- 调用 ----------

    def call(self, method: str, **params: Any) -> dict:
        body = {"token": self.token, "method": method, "params": params}
        payload = (json.dumps(body, ensure_ascii=False) + "\n").encode("utf-8")
        with socket.create_connection(("127.0.0.1", self.port), timeout=30) as sock:
            sock.sendall(payload)
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buf += chunk
        if not buf.strip():
            raise ClientError("服务没有回话")
        return json.loads(buf.decode("utf-8"))

    def fill(self, target: dict, identity: Optional[str] = None,
             purpose: str = "", with_otp: bool = False, submit: bool = True) -> dict:
        """一步到位：找身份 -> 换票据 -> 填。identity 可给标题或 id。"""
        found = self.call("resolve", target=target, purpose=purpose)
        if not found.get("ok"):
            return found
        identity_id = None
        if identity:
            for item in found.get("candidates") or []:
                if identity in (item.get("label"), item.get("id")):
                    identity_id = item.get("id")
                    break
            if identity_id is None:
                return {"ok": False, "result": "denied", "error": "这个目标下没有叫这个名字的身份"}
        else:
            identity_id = found.get("defaultId")
            if not identity_id:
                return {"ok": False, "result": "need_human",
                        "error": "同一目标下有多个身份，需要指定是哪一个",
                        "candidates": found.get("candidates")}
        ticket = self.call("ticket", identityId=identity_id, target=target, purpose=purpose)
        if not ticket.get("ok"):
            return ticket
        return self.call("fill", ticket=ticket["ticket"], withOtp=with_otp, submit=submit)

    def otp(self, target: dict, identity: Optional[str] = None) -> dict:
        found = self.call("resolve", target=target, purpose="otp")
        identity_id = None
        if identity:
            for item in found.get("candidates") or []:
                if identity in (item.get("label"), item.get("id")):
                    identity_id = item.get("id")
                    break
        else:
            identity_id = found.get("defaultId")
        if not identity_id:
            return {"ok": False, "error": "指定不到身份"}
        ticket = self.call("ticket", identityId=identity_id, target=target, purpose="otp")
        if not ticket.get("ok"):
            return ticket
        return self.call("otp", ticket=ticket["ticket"])
