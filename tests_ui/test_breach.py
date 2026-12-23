"""离线弱口令自检：双向命中、索引规模/耗时/体积、幂等、并发安全、无网络。

跑法（离屏）：
  $env:QT_QPA_PLATFORM='offscreen'; python tests_ui\\test_breach.py
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
sys.path.insert(0, APP)
sys.path.insert(0, os.path.join(ROOT, "PwmVault"))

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


WEAK = [
    "password", "admin", "123456", "qwerty", "iloveyou", "monkey",
    "dragon", "letmein", "abc123", "111111", "666666", "woaini",
    "5201314", "buzhidao", "wangyi", "1qaz2wsx", "zxcvbnm", "qwertyuiop",
    "github", "password123",
]

STRONG = [
    "Wx@2026#fL7qBz9", "K7!vZx9$mQ2wR4nT", "9pQ#rT8zLm3kX7vB",
    "Zj!4xY8qW2eR5tU", "M8$kP3vN6bH9cX2f", "Qw!eR5tY7uI9oP",
    "vZ@2kL8nX4cV6bH", "F7#dS3gH9jK2mP5", "tY!6uI8oP2aS4dF",
    "N3$mQ7wE9rT5yU", "X9@cV2bN4mK8lP6", "H4!jR7tY3uI8oP",
    "L5$kZ2xQ9wE4rT", "B7#vC3bN6mK9lP", "G2!hJ5kS8dF4gH",
    "D6$fR3tY7uI9oP", "K4#mN8bV2cX6lP", "W9!qE3rT7yU5iO",
    "Z5$xC2vB8nM4kL", "P3#gH7jK2sD6fR",
]


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="pwm-breach-test-")
    os.environ["LOCALAPPDATA"] = tmp
    os.environ["APPDATA"] = tmp
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

    import breach

    idx = os.path.join(tmp, "weak.idx")

    print("\n[1] 索引规模 / 耗时 / 体积 / 格式")
    t0 = time.perf_counter()
    info = breach.build_index(path=idx)
    elapsed = time.perf_counter() - t0
    size = os.path.getsize(idx)
    chk("条目数在 3 万–8 万", 30000 <= info["count"] <= 80000, f"count={info['count']}")
    chk("首次生成 <3 秒", elapsed < 3.0, f"{elapsed:.2f}s")
    chk("索引体积 <3MB", size < 3 * 1024 * 1024, f"{size} bytes")
    chk("体积与记录数对得上（每条 8 字节）", size == info["count"] * 8,
        f"{size} vs {info['count'] * 8}")

    raw = open(idx, "rb").read()
    blobs = [raw[i:i + 8] for i in range(0, len(raw), 8)]
    chk("索引记录按字典序排序", blobs == sorted(blobs))

    print("\n[2] 幂等：复用已有索引，不重复写盘")
    mtime1 = os.path.getmtime(idx)
    size1 = size
    info2 = breach.build_index(path=idx)
    chk("第二次走复用路径", info2["rebuilt"] is False)
    chk("复用后条目数一致", info2["count"] == info["count"])
    chk("索引文件未被重写",
        os.path.getmtime(idx) == mtime1 and os.path.getsize(idx) == size1)

    print("\n[3] 双向固定样本")
    hit_w = [p for p in WEAK if breach.weak_hit(p)]
    miss_s = [p for p in STRONG if not breach.weak_hit(p)]
    chk("20 条弱口令全中", len(hit_w) == 20,
        f"未中={sorted(set(WEAK) - set(hit_w))}")
    chk("20 条强口令全不中", len(miss_s) == 20,
        f"误报={sorted(set(STRONG) - set(miss_s))}")
    cats = {p: breach.check_password(p)["category"] for p in WEAK}
    chk("命中条目都带类别", all(cats[p] for p in WEAK), cats)

    print("\n[4] 批量比对：命中 / 排除回收站 / 强口令不中")
    ents = [
        {"id": "w1", "title": "弱1", "password": "password", "deletedAt": None},
        {"id": "w2", "title": "弱2", "password": "admin123", "deletedAt": None},
        {"id": "w3", "title": "回收站", "password": "qwerty", "deletedAt": "2026-12-01"},
        {"id": "s1", "title": "强1", "password": STRONG[0], "deletedAt": None},
    ]
    res = breach.check_entries(ents)
    chk("批量命中 2 条", res["total"] == 2, res["hits"])
    chk("回收站条目不参与", all(h["id"] != "w3" for h in res["hits"]))
    chk("命中带标题与类别",
        all(h.get("title") and h.get("category") for h in res["hits"]))

    print("\n[5] 并发安全：多线程同时构建同一索引")
    idx2 = os.path.join(tmp, "weak-concurrent.idx")
    errors: list[str] = []

    def worker() -> None:
        try:
            breach.build_index(path=idx2)
        except Exception as exc:  # noqa: BLE001
            errors.append(repr(exc))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    chk("并发构建无异常", not errors, errors)
    raw2 = open(idx2, "rb").read()
    chk("并发后索引完整可读", len(raw2) % 8 == 0
        and len(raw2) // 8 == info["count"], f"bytes={len(raw2)}")
    chk("并发索引可复用", breach.build_index(path=idx2)["rebuilt"] is False)

    print("\n[6] 无网络迹象：源码不允许联网模块")
    src = open(os.path.join(APP, "breach.py"), encoding="utf-8").read()
    forbidden = ["urllib", "requests", "socket", "http", "ftplib", "ssl",
                 "smtplib", "httpx", "websocket"]
    leaked = [m for m in forbidden
              if f"import {m}" in src or f"from {m}" in src]
    chk("源码未引入任何联网模块", not leaked, leaked)

    print(f"\n通过 {count - len(fails)} 项，失败 {len(fails)}")
    if fails:
        print("失败项：" + "、".join(fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
