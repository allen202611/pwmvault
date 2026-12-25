"""PwmVault 常驻票据服务（47851 通道）的独立入口。

为什么单独一个 exe：
- 不动主 exe 的单实例与 GUI 启动路径（那是用户每天点的东西）
- 常驻监听变成可选组件：谁装谁有，不是所有用户默认多开一个本地端口
- 出包与签名只多一个 exe，主包结构不变

用法：
    PwmVaultServe.exe --port 47851 --home <数据目录>
不传参就用默认（%LOCALAPPDATA%\\PwmVault、47851）。
"""
import os
import sys


def _bootstrap() -> None:
    """把 PwmVault 包目录塞进 sys.path（源码模式与 PyInstaller 目录式都要能跑）。"""
    here = os.path.dirname(os.path.abspath(__file__))
    cands = [os.path.join(here, "PwmVault"), here]
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", "") or os.path.dirname(os.path.abspath(sys.executable))
        cands = [os.path.join(meipass, "PwmVault"), meipass] + cands
    for p in cands:
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)


def main(argv=None) -> int:
    _bootstrap()
    argv = list(sys.argv[1:] if argv is None else argv)
    port = 47851
    home = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("--port",) and i + 1 < len(argv):
            try:
                port = int(argv[i + 1])
            except ValueError:
                pass
            i += 2
            continue
        if a in ("--home",) and i + 1 < len(argv):
            home = argv[i + 1]
            i += 2
            continue
        i += 1
    from pwm import cli as pwm_cli

    return pwm_cli.cmd_serve({"home": home, "port": port})


if __name__ == "__main__":
    raise SystemExit(main())
