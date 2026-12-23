"""浏览器 native messaging 宿主（Chrome / Edge 都会拉起这个 exe）。

浏览器怎么调：注册表里登记一个 .json，指向
    PwmVault.exe --native-host "<扩展ID 的 origin>"
浏览器就把扩展的消息从 stdin 灌进来、把我们的回答从 stdout 拿走，
格式是 4 字节小端长度 + UTF-8 JSON（Chrome 的老规矩，不是 HTTP）。

所以这个文件只干三件事：
1. 把浏览器的请求转成 bridge.talk() 的本机管道请求；
2. 把结果按 native messaging 格式吐回去；
3. 任何异常都变成一句 JSON 错误，绝不往 stdout 里混日志（会直接断开连接）。

单独自测：python native_host.py --selfcheck
"""
from __future__ import annotations

import os
import sys

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _selfcheck() -> int:
    import bridge

    print("令牌文件：", bridge.token_path(), "存在" if bridge.read_token() else "（还没有，说明主程序没起过）")
    print("管道名：", bridge.PIPE_NAME)
    print("ping →", bridge.talk({"op": "ping"}))
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selfcheck" in argv:
        return _selfcheck()

    import bridge

    # 浏览器会塞一个 origin 参数进来；只认自家扩展，别的一律不答
    origin = ""
    for i, a in enumerate(argv):
        if a == "--no-origin" or a == "--parent-window":
            if i + 1 < len(argv):
                continue
        if "://" in a:
            origin = a
    allow = (os.environ.get("PWM_ALLOWED_ORIGIN") or "").strip()
    if allow and origin and origin != allow:
        return 1
    return bridge.main()


if __name__ == "__main__":
    raise SystemExit(main())
