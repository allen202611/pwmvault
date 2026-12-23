"""一次性能力票据。

票据里没有密码。它只证明"有人被授权往某个窗口里填一次"。
- TTL 默认 60 秒，用 1 次即焚（不管填成功还是失败）
- 绑定窗口：pid / hwnd / 标题片段，填之前必须核对
- 票据本身是 128bit 随机串，猜不到、不可枚举
"""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Ticket:
    value: str
    identity_id: str
    target: dict
    purpose: str
    subject: str
    expires_at: float
    uses_left: int = 1
    bind: dict = field(default_factory=dict)
    kind: str = "fill"          # fill | otp
    created_at: float = field(default_factory=time.time)
    consumed_at: Optional[float] = None


class TicketStore:
    def __init__(self) -> None:
        self._items: dict[str, Ticket] = {}
        self._lock = threading.Lock()

    def issue(self, identity_id: str, target: dict, purpose: str, subject: str,
              ttl: float = 60.0, bind: Optional[dict] = None, kind: str = "fill") -> Ticket:
        with self._lock:
            self._sweep()
            ticket = Ticket(
                value=secrets.token_urlsafe(16),
                identity_id=identity_id,
                target=target,
                purpose=purpose,
                subject=subject,
                expires_at=time.time() + ttl,
                bind=bind or {},
                kind=kind,
            )
            self._items[ticket.value] = ticket
            return ticket

    def peek(self, value: str) -> Optional[Ticket]:
        return self._items.get(value)

    def burn(self, value: str, subject: str) -> tuple[Optional[Ticket], str]:
        """校验并立刻作废。返回 (票据, 错误原因)。"""
        with self._lock:
            self._sweep()
            ticket = self._items.get(value)
            if ticket is None:
                return None, "票据不存在、已用过或已过期"
            if ticket.subject != subject:
                # 不同主体不能借用别人的票据；作废，防止试探
                self._items.pop(value, None)
                return None, "票据不属于这个调用方"
            if ticket.uses_left <= 0:
                self._items.pop(value, None)
                return None, "票据已用过"
            if time.time() > ticket.expires_at:
                self._items.pop(value, None)
                return None, "票据已过期"
            ticket.uses_left -= 1
            ticket.consumed_at = time.time()
            if ticket.uses_left <= 0:
                self._items.pop(value, None)
            return ticket, ""

    def _sweep(self) -> None:
        now = time.time()
        for key in [k for k, v in self._items.items() if now > v.expires_at + 5]:
            self._items.pop(key, None)
