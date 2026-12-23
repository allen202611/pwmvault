"""条目到期日。

为什么单独一个文件：
    `expiresAt` 这个字段在库格式里一直存在（网页版也写），但从没被读过 ——
    有数据、没界面，等于没有。这里把"还剩几天"的口径收成一处，
    列表行、详情卡、编辑面板都从这里取，免得三处各算一套。

口径（刻意保守）：
    - 只认 `YYYY-MM-DD` 或带时间的 ISO；其它一律当作"没填"，不猜、不报错。
    - 当天到期算 0 天，显示"今天到期"。
    - 30 天内算"快到期"（琥珀），已过期（负数）算危险（红）。
"""
from __future__ import annotations

from datetime import date, datetime

SOON_DAYS = 30


def parse_day(expires_at: str | None) -> date | None:
    s = (expires_at or "").strip()
    if not s:
        return None
    try:
        if "T" in s or " " in s:
            return datetime.fromisoformat(s.replace(" ", "T")).date()
        return date.fromisoformat(s[:10])
    except Exception:
        pass
    # 手敲不补零也认：2027/1/1、2027.1.1、2027-1-1
    head = s.replace("/", "-").replace(".", "-").split("T")[0][:10]
    parts = head.split("-")
    if len(parts) == 3 and all(p.strip().isdigit() for p in parts):
        try:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))
        except ValueError:
            return None
    return None


def days_left(expires_at: str | None, today: date | None = None) -> int | None:
    """还剩几天；没填或格式不对返回 None。负数是已经过期。"""
    d = parse_day(expires_at)
    if d is None:
        return None
    return (d - (today or date.today())).days


def label(days: int | None, *, long: bool = False, short: bool = False) -> tuple[str, str]:
    """(文案, 级别)。级别给上色用：none / ok / soon / expired。

    short 是给列表行那枚小牌用的：那格只有 50 多像素，
    写"已过期 13 天"会被裁掉尾字，所以行上只说"已过期"。
    """
    if days is None:
        return ("", "none")
    if days < 0:
        return ("已过期" if short else f"已过期 {-days} 天", "expired")
    if days == 0:
        return ("今天到期", "soon")
    if long:
        return (f"还剩 {days} 天", "soon" if days <= SOON_DAYS else "ok")
    if short:
        return (f"{days} 天", "soon" if days <= SOON_DAYS else "ok")
    return (f"{days} 天后到期", "soon" if days <= SOON_DAYS else "ok")


def is_urgent(days: int | None) -> bool:
    """要不要在列表行上挂牌子：只有快到期和已过期值得占那格。"""
    return days is not None and days <= SOON_DAYS
