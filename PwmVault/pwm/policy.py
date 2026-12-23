"""策略层：谁能碰什么、多快、什么时候不许动。

subjects.json 形状（放在库同目录）：
{
  "subjects": [
    {"name": "qiaoshou", "tokenHash": "...", "targets": ["mail.qq.com", "*.gov.cn"],
     "ratePerHour": 10, "allowOtp": true, "allowQuiet": false}
  ],
  "quietHours": ["23:30", "07:00"],
  "freeze": {"windowSeconds": 300, "maxRequests": 3}
}
token 是每个主体自己的口令，服务端只存 sha256 前 16 位。
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import time
from collections import defaultdict, deque
from datetime import datetime
from typing import Optional

from . import matcher


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:16]


DEFAULT_POLICY = {
    "subjects": [
        {
            "name": "qiaoshou",
            "tokenHash": "",
            "targets": ["*"],
            "ratePerHour": 10,
            "allowOtp": True,
            "allowQuiet": False,
        }
    ],
    "quietHours": ["23:30", "07:00"],
    "freeze": {"windowSeconds": 300, "maxRequests": 3},
}


def _minutes(hhmm: str) -> int:
    hh, mm = hhmm.split(":")
    return int(hh) * 60 + int(mm)


class Policy:
    def __init__(self, path: Optional[str] = None):
        self.path = path
        self.data = json.loads(json.dumps(DEFAULT_POLICY))
        self._hits: dict[str, deque] = defaultdict(deque)
        self._identity_hits: dict[str, deque] = defaultdict(deque)
        self._frozen: dict[str, float] = {}
        if path and os.path.exists(path):
            with open(path, "r", encoding="utf-8") as fh:
                self.data.update(json.load(fh))

    # ---------- 主体 ----------

    def subject_by_token(self, token: str) -> Optional[dict]:
        if not token:
            return None
        want = _digest(token)
        for sub in self.data.get("subjects") or []:
            stored = sub.get("tokenHash") or ""
            if stored and stored == want:
                return sub
        return None

    def issue_token(self, name: str, token: str) -> None:
        for sub in self.data.get("subjects") or []:
            if sub.get("name") == name:
                sub["tokenHash"] = _digest(token)
                return
        raise KeyError(name)

    def subject(self, name: str) -> Optional[dict]:
        for sub in self.data.get("subjects") or []:
            if sub.get("name") == name:
                return sub
        return None

    def save(self) -> None:
        if not self.path:
            return
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=2)

    # ---------- 判定 ----------

    def target_allowed(self, subject: dict, target: dict) -> bool:
        host = matcher.norm_host(str(target.get("value") or ""))
        if (target.get("kind") or "domain").lower() != "domain":
            host = str(target.get("value") or "").lower()
        for pattern in subject.get("targets") or []:
            pat = pattern.lower().strip()
            if pat in ("*", "*.*"):
                return True
            # 既支持 *.gov.cn 这类通配，也支持精确域名与其子域
            if fnmatch.fnmatch(host, pat):
                return True
            if host == pat or host.endswith("." + pat.lstrip("*.")):
                return True
        return False

    def rate_ok(self, name: str) -> bool:
        sub = self.subject(name) or {}
        raw = sub.get("ratePerHour")
        limit = 10 if raw is None else int(raw)
        bucket = self._hits[name]
        now = time.time()
        while bucket and now - bucket[0] > 3600:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True

    def note_identity_request(self, identity_id: str) -> bool:
        """同一身份短时间被反复请求 -> 返回 True 表示要冻结。"""
        cfg = self.data.get("freeze") or {}
        window = float(cfg.get("windowSeconds") or 300)
        limit = int(cfg.get("maxRequests") or 3)
        bucket = self._identity_hits[identity_id]
        now = time.time()
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        bucket.append(now)
        if len(bucket) >= limit:
            self._frozen[identity_id] = now + window
            return True
        return False

    def is_frozen(self, identity_id: str) -> bool:
        until = self._frozen.get(identity_id)
        if not until:
            return False
        if time.time() > until:
            self._frozen.pop(identity_id, None)
            return False
        return True

    def unfreeze(self, identity_id: str) -> None:
        self._frozen.pop(identity_id, None)
        self._identity_hits.pop(identity_id, None)

    def in_quiet_hours(self) -> bool:
        rng = self.data.get("quietHours") or ["23:30", "07:00"]
        if len(rng) != 2:
            return False
        now = datetime.now()
        cur = now.hour * 60 + now.minute
        start, end = _minutes(rng[0]), _minutes(rng[1])
        if start == end:
            return False
        if start < end:
            return start <= cur < end
        return cur >= start or cur < end
