"""打开网址之后的「自动打字」。

流程：等浏览器窗口成为前台 → 再等一小会儿让页面挂完 → 逐字键入账号 → Tab → 密码 →（可选）回车。
每一步之间复核前台窗口，一变就立刻停，绝不继续敲。

返回的码是给界面看的，界面据此给人话：
    OK           成功
    NOT_READY    等不到可输入的页面
    FOCUS_LOST   中途焦点跑了
    BLOCKED      被安全控件/UIPI 挡住，或连续失败太多次
    ABORTED      超时
"""
from __future__ import annotations

import time
from typing import Optional

POLL = 0.2
SETTLE = 0.6          # 浏览器起来后，再给它一点时间画页面
MAX_STRIKE = 3        # 同一身份连续失败几次就停手


class StrikeBook:
    """同一身份连续失败计数，成功一次清零。"""

    def __init__(self) -> None:
        self._strikes: dict[str, int] = {}

    def bump(self, identity_id: str) -> int:
        self._strikes[identity_id] = self._strikes.get(identity_id, 0) + 1
        return self._strikes[identity_id]

    def clear(self, identity_id: str) -> None:
        self._strikes.pop(identity_id, None)

    def blocked(self, identity_id: str) -> bool:
        return self._strikes.get(identity_id, 0) >= MAX_STRIKE


def wait_for_browser(injector, before: dict, timeout: float) -> tuple[Optional[dict], str]:
    """等到「浏览器窗口 + 跟前台那会儿不是同一个画面」再动手。

    只认浏览器不够——点「打开」时本来就在浏览器里，标题一换才算真跳过去了。
    宁可多等一会儿，也不往原来那页乱敲。
    """
    old_hwnd = int((before or {}).get("hwnd") or 0)
    old_title = str((before or {}).get("title") or "")
    deadline = time.time() + timeout
    while time.time() < deadline:
        fg = injector.foreground()
        if fg and fg.get("hwnd") and injector.is_browser(fg):
            moved = bool(old_hwnd) and int(fg.get("hwnd") or 0) != old_hwnd
            retitled = str(fg.get("title") or "") != old_title
            if moved or retitled:
                time.sleep(SETTLE)
                again = injector.foreground()
                if again and again.get("hwnd") == fg.get("hwnd"):
                    return again, "OK"
        time.sleep(POLL)
    return None, "NOT_READY"


def run(injector, account: str, password: str, *, wait_ms: int = 8000,
        submit: bool = True, strikes: Optional[StrikeBook] = None,
        identity_id: str = "", before: Optional[dict] = None) -> dict:
    strikes = strikes or StrikeBook()
    if strikes.blocked(identity_id):
        return {"ok": False, "code": "BLOCKED", "detail": "这条已经连续失败三次，先停手"}

    start = time.time()
    # 点「打开」那一刻的画面由界面报上来；页面秒开时靠它认出「确实换了画面」
    before = before or (injector.foreground() or {})
    fg, code = wait_for_browser(injector, before, wait_ms / 1000.0)
    if fg is None:
        strikes.bump(identity_id)
        return {"ok": False, "code": code,
                "detail": "等不到能输入的页面（没跳过去，或者还是原来那一页）"}

    result = injector.type_login(
        account=account, password=password, submit=submit,
        expect_hwnd=int(fg.get("hwnd")),
    )
    if result.get("ok"):
        strikes.clear(identity_id)
        result["elapsed"] = round(time.time() - start, 2)
        return result

    strikes.bump(identity_id)
    return result
