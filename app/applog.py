"""运行日志 + 崩溃记录。

产品给别人装，出问题得有东西可查：
  %LOCALAPPDATA%\\PwmVault\\logs\\app.log        运行日志（1MB 轮转，留 3 份）
  %LOCALAPPDATA%\\PwmVault\\logs\\crash-<时间>.txt 未捕获异常（含调用栈）

刻意不联网、不上传：密码保险柜最不该做的就是往外发东西。
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import time
import traceback


def log_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    d = os.path.join(base, "PwmVault", "logs")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        pass
    return d


def setup(level: int = logging.INFO) -> logging.Logger:
    """装好文件日志；返回本程序用的 logger。重复调用不会重复挂 handler。"""
    logger = logging.getLogger("pwm")
    if getattr(logger, "_pwm_ready", False):
        return logger
    logger.setLevel(level)
    logger.propagate = False
    try:
        path = os.path.join(log_dir(), "app.log")
        h = logging.handlers.RotatingFileHandler(
            path, maxBytes=1024 * 1024, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S"))
        logger.addHandler(h)
    except OSError:
        logger.addHandler(logging.NullHandler())
    logger._pwm_ready = True          # type: ignore[attr-defined]
    return logger


def _write_crash(text: str) -> str:
    path = os.path.join(log_dir(), time.strftime("crash-%Y%m%d-%H%M%S.txt"))
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text)
    except OSError:
        return ""
    return path


def install_excepthook() -> None:
    """未捕获异常：写 crash 文件 + 记日志，别让窗口无声消失。"""
    logger = setup()

    def _hook(exc_type, exc, tb):
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        head = (f"时间：{time.strftime('%Y-%m-%d %H:%M:%S')}\n"
                f"版本：{_version_text()}\n"
                f"Python：{sys.version.split()[0]}\n"
                f"冻结：{getattr(sys, 'frozen', False)}\n"
                f"路径：{sys.executable}\n")
        where = _write_crash(head + "\n" + text)
        logger.error("未捕获异常：%s", (exc or exc_type).__repr__() if exc else exc_type)
        logger.error("%s", text)
        if where:
            logger.error("已写入崩溃记录：%s", where)
        # 保留默认行为（控制台模式能看到，窗口模式不弹）
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = _hook

    # 线程里炸的也要记一笔
    import threading

    def _thread_hook(args):
        text = "".join(traceback.format_exception(
            args.exc_type, args.exc_value, args.exc_traceback))
        where = _write_crash(f"线程：{getattr(args.thread, 'name', '?')}\n\n{text}")
        logger.error("线程未捕获异常：%s", args.exc_value)
        if where:
            logger.error("已写入崩溃记录：%s", where)

    try:
        threading.excepthook = _thread_hook
    except Exception:                 # noqa: BLE001
        pass


def _version_text() -> str:
    try:
        from version import DISPLAY

        return DISPLAY
    except Exception:                 # noqa: BLE001
        return "?"
