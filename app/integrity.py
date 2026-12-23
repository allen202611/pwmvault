"""启动自检：解锁后把库的结构扫一遍。

不查密码强弱（那是安全检查的事），只查"这份数据还完整吗"：
结构对不对、id 有没有撞、字段类型有没有被别的工具写坏、回收站和条目有没有串。
发现 fatal/error 就别闷着，直接让用户去备份里挑一份恢复。
"""

from __future__ import annotations

from typing import Any

FATAL = "fatal"      # 整个库没法用
ERROR = "error"      # 某条坏了，其它还能用
WARN = "warn"        # 能用，但迟早出问题

_LEVEL_RANK = {FATAL: 0, ERROR: 1, WARN: 2}


def check(data: Any) -> dict:
    """扫一遍，返回 {ok, problems, stats}。不修改 data。"""
    problems: list[dict] = []

    def add(level: str, code: str, text: str) -> None:
        problems.append({"level": level, "code": code, "text": text})

    if not isinstance(data, dict):
        add(FATAL, "not_dict", "库内容不是一个对象，这份数据读不懂")
        return {"ok": False, "problems": problems, "stats": {}}

    entries = data.get("entries")
    if not isinstance(entries, list):
        add(FATAL, "entries_not_list", "条目区不是列表，列表页没法显示")
        entries = []
    trash = data.get("trash", [])
    if not isinstance(trash, list):
        add(ERROR, "trash_not_list", "回收站不是列表，里面那几条读不出来")
        trash = []
    audit = data.get("audit", [])
    if not isinstance(audit, list):
        add(WARN, "audit_not_list", "审计记录不是列表，历史动作看不到")
        audit = []

    settings = data.get("settings")
    if settings is not None and not isinstance(settings, dict):
        add(ERROR, "settings_not_dict", "设置区不是对象，设置面板会读不到值")

    seen_ids: dict[str, int] = {}
    alive = 0
    missing_title = 0
    missing_pwd = 0
    bad_history = 0
    ghosts = 0
    history_total = 0

    for idx, ent in enumerate(entries):
        if not isinstance(ent, dict):
            add(ERROR, f"entry_{idx}_not_dict", f"第 {idx + 1} 条不是对象，跳过")
            continue
        eid = ent.get("id")
        if not isinstance(eid, str) or not eid.strip():
            add(ERROR, f"entry_{idx}_no_id", f"第 {idx + 1} 条没有 id，改它可能改错人")
        else:
            seen_ids[eid] = seen_ids.get(eid, 0) + 1

        if not ent.get("deletedAt"):
            alive += 1
        else:
            ghosts += 1

        if not str(ent.get("title") or "").strip():
            missing_title += 1

        pwd = ent.get("password", "")
        if not isinstance(pwd, str):
            add(ERROR, f"entry_{idx}_pwd_not_str",
                f"「{ent.get('title') or '未命名'}」的密码不是文本")
        template = str(ent.get("template") or "login")
        if not pwd and template != "note":
            missing_pwd += 1

        hist = ent.get("history")
        history_total += len(hist) if isinstance(hist, list) else 0
        if hist is not None and not isinstance(hist, list):
            bad_history += 1
        elif isinstance(hist, list) and any(
                not isinstance(h, dict) or "password" not in h for h in hist):
            bad_history += 1

    dup = {k: v for k, v in seen_ids.items() if v > 1}
    if dup:
        sample = "、".join(list(dup)[:3])
        add(ERROR, "dup_id", f"{len(dup)} 个 id 重复（{sample}），改一条可能改到另一条")

    if missing_title:
        add(WARN, "no_title", f"{missing_title} 条没有标题，列表里会显示「未命名」")
    if missing_pwd:
        add(WARN, "no_password", f"{missing_pwd} 条没存密码（不是笔记模板）")
    if bad_history:
        add(WARN, "bad_history", f"{bad_history} 条的历史密码结构不对，翻旧密码可能出错")
    if ghosts:
        add(WARN, "ghost_in_entries",
            f"{ghosts} 条已删除的记录还留在条目区（应该在回收站）")

    # 回收站里的条目不该有 id 撞活着的条目：撞了两边都能编辑同一条
    live_ids = {e.get("id") for e in entries if isinstance(e, dict) and not e.get("deletedAt")}
    clash = [e.get("id") for e in trash
             if isinstance(e, dict) and e.get("id") in live_ids]
    if clash:
        add(ERROR, "trash_clash",
            f"回收站里有 {len(clash)} 条和现有条目 id 相同，恢复时会打架")

    problems.sort(key=lambda p: _LEVEL_RANK.get(p["level"], 9))
    worst = problems[0]["level"] if problems else None
    stats = {
        "entries": len(entries),
        "alive": alive,
        "trash": len(trash),
        "audit": len(audit),
        "history": history_total,
        "problems": len(problems),
        "worst": worst,
    }
    return {"ok": worst not in (FATAL, ERROR), "problems": problems, "stats": stats}


def headline(result: dict) -> str:
    """一句话总结，给 toast 用。没问题返空串。"""
    probs = result.get("problems") or []
    if not probs:
        return ""
    fatal = sum(1 for p in probs if p["level"] == FATAL)
    err = sum(1 for p in probs if p["level"] == ERROR)
    warn = sum(1 for p in probs if p["level"] == WARN)
    if fatal:
        return f"库结构有 {fatal} 处致命问题，去「备份与恢复」挑一份恢复"
    parts = []
    if err:
        parts.append(f"{err} 处错误")
    if warn:
        parts.append(f"{warn} 处提醒")
    tail = "去「备份与恢复」挑一份恢复更稳" if err else "不影响使用"
    return "库自检：" + "、".join(parts) + f" · {tail}"
