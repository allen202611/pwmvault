# -*- coding: utf-8 -*-
"""详情卡底部读一行"上次用过"，数据来自 lastUsedAt / lastUsed（两套都认）。"""
import io

p = r"D:\PwmVault\repo\app\screen_list.py"
s = io.open(p, encoding="utf-8").read()

# 1) item 带上使用时间
old = '''            # 到期：只在这里算一次，行上和详情卡共用
            "exp": _days_left(e.get("expiresAt")),'''
new = '''            # 到期：只在这里算一次，行上和详情卡共用
            "exp": _days_left(e.get("expiresAt")),
            # 上次用过：老库里叫 lastUsed，桌面端写 lastUsedAt，都认
            "used": (e.get("lastUsedAt") or e.get("lastUsed") or ""),'''
assert old in s
s = s.replace(old, new)

# 2) 相对时间小工具（放在 _shift 前面）
old = '''def _shift(c: QColor, d: int) -> QColor:'''
new = '''def _ago(iso: str) -> str:
    """把 ISO 时间说成人话：刚刚 / 8 分钟前 / 3 小时前 / 2 天前。"""
    s = (iso or "").strip()
    if not s:
        return ""
    try:
        from datetime import datetime

        d = datetime.fromisoformat(s.replace(" ", "T"))
        import time as _t

        if d.tzinfo is None:
            age = _t.time() - d.timestamp()
        else:
            age = _t.time() - d.timestamp()
    except Exception:
        return ""
    if age < 0:
        return "刚刚"
    if age < 60:
        return "刚刚"
    if age < 3600:
        return f"{max(1, int(age // 60))} 分钟前"
    if age < 86400:
        return f"{int(age // 3600)} 小时前"
    if age < 86400 * 30:
        return f"{int(age // 86400)} 天前"
    return f"{int(age // (86400 * 30))} 个月前"


def _shift(c: QColor, d: int) -> QColor:'''
assert old in s
s = s.replace(old, new, 1)

# 3) 详情卡底部：VAULT 与 AES 之间插"上次用过"
old = '''        p.drawText(x0, top + 160, "VAULT   vault.pvault")
        fm10 = QFontMetrics(font_num(10))'''
new = '''        p.drawText(x0, top + 160, "VAULT   vault.pvault")
        _used = _ago(item.get("used") or "") if item else ""
        if _used:
            p.setPen(QColor("#7E8790"))
            p.drawText(x0 + 148, top + 160, f"上次用过 {_used}")
        p.setPen(C_TEXT_OFF)
        fm10 = QFontMetrics(font_num(10))'''
assert old in s
s = s.replace(old, new)

io.open(p, "w", encoding="utf-8", newline="\n").write(s)
print("screen_list patched")
