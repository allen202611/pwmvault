"""把 build/donate.json 编译成 app/donate_config.py（内嵌常量 + 摘要）。

用法：
  python build\\make_donate.py                 # 生成 app/donate_config.py
  python build\\make_donate.py --show          # 只看当前配置与摘要
  python build\\make_donate.py --set-url https://afdian.net/a/xxx
  python build\\make_donate.py --set-qr D:\\path\\qr.png
  python build\\make_donate.py --clear         # 清空（页面走空态）
  python build\\make_donate.py --check         # 只校验 app/donate_config.py 是否与 donate.json 一致

摘要口径与 app/donate.py 完全一致：字段排序 + 紧凑分隔符 + UTF-8 的 SHA-256。
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(HERE, "donate.json")
OUT = os.path.join(ROOT, "app", "donate_config.py")

DEFAULTS = {"url": "", "qr": "", "note": ""}


def canonical(data: dict) -> bytes:
    return json.dumps({"url": data.get("url", ""), "qr": data.get("qr", ""),
                       "note": data.get("note", "")},
                      ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def digest_of(data: dict) -> str:
    return hashlib.sha256(canonical(data)).hexdigest()


def load() -> dict:
    if not os.path.exists(SRC):
        return dict(DEFAULTS)
    with open(SRC, "r", encoding="utf-8") as f:
        raw = json.load(f)
    out = dict(DEFAULTS)
    for k in DEFAULTS:
        out[k] = str(raw.get(k) or "").strip()
    return out


def save(cfg: dict) -> None:
    with open(SRC, "w", encoding="utf-8", newline="\n") as f:
        json.dump({k: cfg[k] for k in DEFAULTS}, f, ensure_ascii=False, indent=2)
        f.write("\n")


def render(cfg: dict) -> str:
    d = digest_of(cfg)
    qr = cfg["qr"]
    lines = [
        '"""支持作者的入口数据 —— 由 build/make_donate.py 生成，不要手改。"""',
        "",
        f"DONATE_URL = {json.dumps(cfg['url'], ensure_ascii=False)}",
        f"DONATE_NOTE = {json.dumps(cfg['note'], ensure_ascii=False)}",
        f"DONATE_DIGEST = {json.dumps(d)}",
        "",
    ]
    if qr:
        lines.append("# 收款码（base64 PNG，原图不改写；只做尺寸提示）")
        lines.append(f"DONATE_QR_B64 = {json.dumps(qr)}")
    else:
        lines.append('DONATE_QR_B64 = ""')
    lines.append("")
    return "\n".join(lines)


def current_out() -> str:
    if not os.path.exists(OUT):
        return ""
    with open(OUT, "r", encoding="utf-8") as f:
        return f.read()


def cmd_show(cfg: dict) -> None:
    print(f"donate.json  url={cfg['url'] or '(空)'}")
    print(f"             qr={'%d 字节 base64' % len(cfg['qr']) if cfg['qr'] else '(空)'}")
    print(f"             note={cfg['note'] or '(空)'}")
    print(f"摘要          {digest_of(cfg)}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="生成打赏入口常量")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--set-url")
    ap.add_argument("--set-note")
    ap.add_argument("--set-qr")
    ap.add_argument("--clear", action="store_true")
    a = ap.parse_args(argv)

    cfg = load()
    if a.clear:
        cfg = dict(DEFAULTS)
        save(cfg)
    if a.set_url is not None:
        cfg["url"] = a.set_url.strip()
        save(cfg)
    if a.set_note is not None:
        cfg["note"] = a.set_note.strip()
        save(cfg)
    if a.set_qr is not None:
        path = a.set_qr
        if not os.path.exists(path):
            print(f"找不到图片：{path}", file=sys.stderr)
            return 2
        with open(path, "rb") as f:
            blob = f.read()
        if not blob.startswith(b"\x89PNG"):
            print("只收 PNG（二维码请存成 PNG，别用 JPG，容易糊）", file=sys.stderr)
            return 2
        cfg["qr"] = base64.b64encode(blob).decode("ascii")
        save(cfg)
        print(f"收入收款码 {len(blob)} 字节")

    text = render(cfg)
    if a.show:
        cmd_show(cfg)
    if a.check:
        ok = current_out().strip() == text.strip()
        print("donate_config.py 与 donate.json 一致" if ok else
              "donate_config.py 不一致：跑一次 python build\\make_donate.py 重新生成")
        return 0 if ok else 1

    if not (a.show or a.check):
        with open(OUT, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        cmd_show(cfg)
        print(f"→ {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
