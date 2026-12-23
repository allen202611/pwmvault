"""密码保险柜 安装器 / 卸载器（单文件，按当前用户装，不要管理员权限）。

为什么不用 Inno Setup：那玩意装机器级、要提权；这个产品装到
%LOCALAPPDATA%\\Programs\\PwmVault 就够了，卸载项挂 HKCU，用户双击即装、
控制面板里能正常卸载，全程不弹 UAC。

它能干的事：
    PwmVault-Setup-0.5.0.exe                   图形界面安装（推荐）
    PwmVault-Setup-0.5.0.exe /S /D=C:\\x       静默安装到指定目录（无人值守用）
    PwmVault-Setup-0.5.0.exe --uninstall       图形界面卸载（问要不要留数据）
    PwmVault-Setup-0.5.0.exe --uninstall --silent --keep-data

装的东西：
    <目录>\\PwmVault.exe + _internal\\      主程序
    <目录>\\extension\\                     浏览器扩展（要手动加载一次）
    <目录>\\uninstall.exe                   卸载器本体（控制面板指向它）
    桌面 / 开始菜单快捷方式
    HKCU\\...\\Uninstall\\PwmVault           控制面板里的「应用和功能」条目
    HKCU 里浏览器本机桥的注册（Chrome / Edge / Chromium）

数据（库、备份、日志）在 %LOCALAPPDATA%\\PwmVault，卸载默认保留。
"""
from __future__ import annotations

import argparse
import ctypes
import io
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile

APP_NAME = "密码保险柜"
APP_ID = "PwmVault"
EXE_NAME = "PwmVault.exe"
PUBLISHER = "PwmVault"
VERSION = "0.7.0"

HERE = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))


# ---------------------------------------------------------------- 基础工具
def local_appdata() -> str:
    return os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")


def default_dir() -> str:
    return os.path.join(local_appdata(), "Programs", APP_ID)


def data_dir() -> str:
    return os.path.join(local_appdata(), APP_ID)


def log_path() -> str:
    return os.path.join(os.environ.get("TEMP") or ".", "PwmVault-setup.log")


def log(msg: str) -> None:
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    try:
        with open(log_path(), "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass
    try:
        if sys.stdout is not None:          # 无控制台的 exe 里 stdout 是 None
            print(line)
    except Exception:
        pass


def payload_path() -> str:
    """payload.zip 跟安装器放一起；也允许同名 .zip 在上一级（打包目录结构不同）。"""
    for cand in (
        os.path.join(HERE, "payload.zip"),
        os.path.join(HERE, "..", "payload.zip"),
        os.path.join(HERE, "PwmVault-payload.zip"),
    ):
        p = os.path.abspath(cand)
        if os.path.exists(p):
            return p
    return os.path.join(HERE, "payload.zip")


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    log("run: " + " ".join(cmd))
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def kill_running() -> None:
    """装/卸之前先把正在跑的密码保险柜关掉，否则文件被占用。"""
    run(["taskkill", "/IM", EXE_NAME, "/T", "/F"])


def make_shortcut(lnk: str, target: str, args: str = "", icon: str = "",
                  workdir: str = "", desc: str = "") -> bool:
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath='%s';$s.Arguments='%s';$s.WorkingDirectory='%s';"
        "$s.IconLocation='%s';$s.Description='%s';$s.Save()"
        % (lnk, target, args, workdir or os.path.dirname(target), icon or target, desc)
    )
    p = run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps])
    return p.returncode == 0 and os.path.exists(lnk)


def refresh_icon_cache() -> None:
    """让资源管理器重读图标缓存。

    换了程序图标但桌面还是旧图，几乎都是 explorer 的 iconcache 在捣鬼。
    这里做两件事：删掉三个 iconcache_*.db（删不掉就跳过，explorer 会重建）、
    再让 shell 重新广播图标变更。任何一步失败都不算安装失败。
    """
    try:
        local = os.environ.get("LOCALAPPDATA") or ""
        cache_dir = os.path.join(local, "Microsoft", "Windows", "Explorer")
        if os.path.isdir(cache_dir):
            for name in os.listdir(cache_dir):
                if name.lower().startswith("iconcache") and name.lower().endswith(".db"):
                    try:
                        os.remove(os.path.join(cache_dir, name))
                    except OSError:
                        pass
    except Exception:
        pass
    for cmd in (["ie4uinit.exe", "-show"], ["ie4uinit.exe", "-ClearIconCache"]):
        try:
            run(cmd, timeout=15)
        except Exception:
            pass


def desktop_dir() -> str:
    try:
        buf = ctypes.create_unicode_buffer(260)
        # CSIDL_DESKTOPDIRECTORY = 0x0010
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)
        if buf.value:
            return buf.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def start_menu_dir() -> str:
    return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"),
                        "Microsoft", "Windows", "Start Menu", "Programs")


# ---------------------------------------------------------------- 注册表
UNINST_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PwmVault"


def write_uninstall_key(target_dir: str, size_kb: int) -> None:
    import winreg

    exe = os.path.join(target_dir, EXE_NAME)
    uninst = os.path.join(target_dir, "uninstall.exe")
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINST_KEY, 0, winreg.KEY_WRITE) as k:
        vals = {
            "DisplayName": APP_NAME,
            "DisplayVersion": VERSION,
            "Publisher": PUBLISHER,
            "DisplayIcon": exe,
            "InstallLocation": target_dir,
            "UninstallString": f'"{uninst}" --uninstall',
            "QuietUninstallString": f'"{uninst}" --uninstall --silent --keep-data',
            "EstimatedSize": size_kb,
            "NoModify": 1,
            "NoRepair": 1,
        }
        for name, val in vals.items():
            kind = winreg.REG_DWORD if isinstance(val, int) else winreg.REG_SZ
            winreg.SetValueEx(k, name, 0, kind, val)


def delete_uninstall_key() -> None:
    import winreg

    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINST_KEY)
    except FileNotFoundError:
        pass


# ---------------------------------------------------------------- 安装
def installed_version(target_dir: str) -> str:
    meta = os.path.join(target_dir, "install.json")
    if not os.path.exists(meta):
        return ""
    try:
        with open(meta, "r", encoding="utf-8") as fh:
            return str(json.load(fh).get("version") or "")
    except Exception:
        return ""


def install(target_dir: str, *, desktop: bool = True, shortcuts: bool = True,
            register_bridge: bool = True, progress=None) -> None:
    def step(msg: str) -> None:
        log(msg)
        if progress:
            progress(msg)

    src = payload_path()
    if not os.path.exists(src):
        raise SystemExit(f"找不到 payload.zip：{src}（安装包不完整，重新下载）")

    step("关闭正在运行的密码保险柜…")
    kill_running()
    time.sleep(0.4)

    step(f"解包到 {target_dir} …")
    os.makedirs(target_dir, exist_ok=True)
    with zipfile.ZipFile(src) as zf:
        names = zf.namelist()
        total = len(names)
        for i, name in enumerate(names, 1):
            zf.extract(name, target_dir)
            if progress and i % 200 == 0:
                progress(f"解包 {i}/{total} …")

    exe = os.path.join(target_dir, EXE_NAME)
    if not os.path.exists(exe):
        raise SystemExit(f"解包后没找到 {EXE_NAME}，安装包坏了")

    # 卸载器：把安装器自己复制进去，卸载时就不依赖下载目录还在
    me = sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)
    try:
        shutil.copy2(me, os.path.join(target_dir, "uninstall.exe"))
    except Exception as exc:                       # noqa: BLE001
        step(f"[warn] 卸载器没复制进去：{exc}")

    # 扩展：放在数据目录，升级覆盖程序时不用重装扩展
    ext_src = os.path.join(HERE, "ext", "browser")
    if not os.path.isdir(ext_src):
        ext_src = os.path.join(HERE, "..", "ext", "browser")
    ext_dst = os.path.join(data_dir(), "extension")
    if os.path.isdir(ext_src):
        step("放好浏览器扩展…")
        if os.path.isdir(ext_dst):
            shutil.rmtree(ext_dst, ignore_errors=True)
        shutil.copytree(ext_src, ext_dst)

    step("写控制面板卸载项…")
    size_kb = 0
    for root, _dirs, files in os.walk(target_dir):
        for f in files:
            try:
                size_kb += os.path.getsize(os.path.join(root, f)) // 1024
            except OSError:
                pass
    write_uninstall_key(target_dir, size_kb)

    if shortcuts:
        step("建快捷方式…")
        # 图标：拷一份带版本号的 .ico 到程序目录，快捷方式指向它。
        # 指 exe 内资源的话，换图标后资源管理器常常还在用旧缓存；换文件名必然重读。
        icon_path = exe
        try:
            ico_candidates = (
                os.path.join(target_dir, "pwm.ico"),
                os.path.join(target_dir, "_internal", "pwm.ico"),
                os.path.join(getattr(sys, "_MEIPASS", HERE), "pwm.ico"),
                os.path.join(HERE, "pwm.ico"),
            )
            ico_src = next((c for c in ico_candidates if os.path.exists(c)), "")
            ico_dst = os.path.join(target_dir, f"pwm-{VERSION}.ico")
            if ico_src:
                shutil.copy2(ico_src, ico_dst)
                icon_path = ico_dst
            else:
                step("[warn] 没找到 pwm.ico，快捷方式退回 exe 自带图标")
        except Exception as exc:                    # noqa: BLE001
            step(f"[warn] 图标没拷进去，退回用 exe 自带图标：{exc}")
        lnk_args = ""   # 不留死坐标：默认落在主屏中间，副屏要用自己拖
        make_shortcut(os.path.join(start_menu_dir(), f"{APP_NAME}.lnk"), exe, lnk_args,
                      icon=icon_path, workdir=target_dir, desc="密码保险柜")
        if desktop:
            make_shortcut(os.path.join(desktop_dir(), f"{APP_NAME}.lnk"), exe, lnk_args,
                          icon=icon_path, workdir=target_dir, desc="密码保险柜")
        refresh_icon_cache()

    if register_bridge:
        # 新版走回环 HTTP，不再需要注册表宿主；这里只清理老版本留下的注册项，
        # 免得老扩展在浏览器里一直报“本机程序没响应”。
        step("清理旧版本注册的浏览器桥…")
        p = run([exe, "--unregister-bridge"])
        if p.returncode != 0:
            step(f"[warn] 旧桥注册项没清干净（不影响使用）：{(p.stderr or p.stdout or '').strip()[:160]}")

    with open(os.path.join(target_dir, "install.json"), "w", encoding="utf-8") as fh:
        json.dump({
            "version": VERSION,
            "installedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "target": target_dir,
            "data": data_dir(),
            "extension": ext_dst,
        }, fh, ensure_ascii=False, indent=2)

    step("装好了。")


# ---------------------------------------------------------------- 卸载
def uninstall(target_dir: str, *, keep_data: bool = True, progress=None) -> None:
    def step(msg: str) -> None:
        log(msg)
        if progress:
            progress(msg)

    step("关闭正在运行的密码保险柜…")
    kill_running()
    time.sleep(0.4)

    exe = os.path.join(target_dir, EXE_NAME)
    if os.path.exists(exe):
        step("注销浏览器本机桥…")
        run([exe, "--unregister-bridge"])

    step("删快捷方式…")
    for lnk in (os.path.join(start_menu_dir(), f"{APP_NAME}.lnk"),
                os.path.join(desktop_dir(), f"{APP_NAME}.lnk")):
        try:
            os.remove(lnk)
        except FileNotFoundError:
            pass

    step("删控制面板条目…")
    delete_uninstall_key()

    # 自删：卸载器自己正在运行，先把自己挪到临时目录再删
    me = os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__)
    step("删程序文件…")
    moved = None
    if os.path.normcase(os.path.dirname(me)) == os.path.normcase(os.path.abspath(target_dir)):
        moved = os.path.join(os.environ.get("TEMP") or ".", f"pwm-uninst-{os.getpid()}.tmp")
        try:
            shutil.copy2(me, moved)
            # 不能等它：父进程自己就是 target 里的 uninstall.exe，
            # 只要父进程还在，那个文件就删不掉。派出去后父进程立刻退。
            subprocess.Popen([moved, "--uninstall", "--silent", "--finish-removal",
                              "--dir", target_dir,
                              "--keep-data" if keep_data else "--purge-data"],
                             creationflags=0x08000000)
            step("已交给后台清理，窗口可以关了。")
            return
        except Exception as exc:                  # noqa: BLE001
            step(f"[warn] 自删没成功，请手动删目录：{exc}")
    _rm_with_retry(target_dir, 20)

    if not keep_data:
        step("删数据（库、备份、日志）…")
        _rm_with_retry(data_dir(), 10)
    else:
        step(f"数据留在 {data_dir()}（要清就把这个文件夹删掉）")

    step("卸完了。")


def _force_rm(path: str) -> None:
    """删目录，遇到只读/被杀软抓住的文件先放开权限再删，不抛异常。"""
    import stat as _stat

    def _onexc(func, p, exc):
        try:
            os.chmod(p, _stat.S_IWRITE)
            func(p)
        except Exception:
            pass

    if not os.path.isdir(path):
        return
    try:
        shutil.rmtree(path, onexc=_onexc)          # py3.12+
    except TypeError:
        shutil.rmtree(path, ignore_errors=True)
    except Exception:
        pass


def _rm_with_retry(path: str, seconds: float = 20.0) -> bool:
    deadline = time.monotonic() + seconds
    while os.path.isdir(path) and time.monotonic() < deadline:
        _force_rm(path)
        if not os.path.isdir(path):
            return True
        time.sleep(0.4)
    return not os.path.isdir(path)


def finish_removal(target_dir: str, keep_data: bool) -> int:
    """被挪到临时目录的卸载器回来收尾：父进程退出后目录才删得干净。"""
    ok = _rm_with_retry(target_dir, 60)
    if not ok:
        # 还删不掉（多半是杀软正在扫那个 big exe）：交给 cmd 过几秒再来一遍
        log("目录还在，转交 cmd 延迟清理")
        try:
            subprocess.Popen(
                ["cmd", "/c", f'ping -n 5 127.0.0.1 >nul & rmdir /s /q "{target_dir}"'],
                creationflags=0x08000000,
            )
        except Exception as exc:                   # noqa: BLE001
            log(f"延迟清理没派出去：{exc}")
    if not keep_data:
        _rm_with_retry(data_dir(), 10)
    log("收尾完成")
    return 0


# ---------------------------------------------------------------- 图形界面
def gui() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox

    BG, PANEL, LINE = "#14161A", "#1E2126", "#3A4048"
    TEXT, DIM, GLOW = "#E6E8EB", "#9AA3AD", "#4DFFA6"

    root = tk.Tk()
    root.title(f"{APP_NAME} 安装程序 {VERSION}")
    root.configure(bg=BG)
    root.geometry("560x420")
    root.resizable(False, False)
    try:
        ico = os.path.join(HERE, "pwm.ico")
        if not os.path.exists(ico):
            ico = os.path.join(HERE, "..", "build", "pwm.ico")
        if os.path.exists(ico):
            root.iconbitmap(ico)
    except Exception:
        pass

    tk.Label(root, text=APP_NAME, bg=BG, fg=TEXT,
             font=("Microsoft YaHei UI", 20, "bold")).place(x=28, y=22)
    tk.Label(root, text=f"本地密码保险柜 · {VERSION} · 按当前用户安装，不需要管理员",
             bg=BG, fg=DIM, font=("Microsoft YaHei UI", 9)).place(x=28, y=58)

    tk.Label(root, text="安装到", bg=BG, fg=DIM, font=("Microsoft YaHei UI", 9)).place(x=28, y=98)
    var_dir = tk.StringVar(value=default_dir())
    ent = tk.Entry(root, textvariable=var_dir, bg=PANEL, fg=TEXT, insertbackground=TEXT,
                   relief="flat", bd=0, font=("Consolas", 10))
    ent.place(x=28, y=120, width=430, height=30)
    tk.Frame(root, bg=LINE, height=1).place(x=28, y=150, width=430)

    def browse():
        p = filedialog.askdirectory(initialdir=os.path.dirname(var_dir.get()))
        if p:
            var_dir.set(os.path.join(p, APP_ID) if os.path.basename(p) != APP_ID else p)

    tk.Button(root, text="改…", command=browse, bg=PANEL, fg=TEXT, activebackground=LINE,
              activeforeground=TEXT, relief="flat", bd=0,
              font=("Microsoft YaHei UI", 9)).place(x=466, y=120, width=64, height=30)

    v_desk = tk.BooleanVar(value=True)
    v_menu = tk.BooleanVar(value=True)
    v_bridge = tk.BooleanVar(value=True)
    for i, (var, label) in enumerate([
        (v_desk, "在桌面放快捷方式"),
        (v_menu, "在开始菜单放快捷方式"),
        (v_bridge, "清理旧版本注册的浏览器桥"),
    ]):
        tk.Checkbutton(root, text=label, variable=var, bg=BG, fg=TEXT, selectcolor=PANEL,
                       activebackground=BG, activeforeground=TEXT, bd=0, highlightthickness=0,
                       font=("Microsoft YaHei UI", 9)).place(x=24, y=168 + i * 28)

    out = tk.Text(root, bg=PANEL, fg=DIM, relief="flat", bd=0,
                  font=("Consolas", 8), height=6, wrap="word")
    out.place(x=28, y=262, width=502, height=96)

    def say(msg: str) -> None:
        out.insert("end", msg + "\n")
        out.see("end")
        root.update()

    btn = tk.Button(root, text="安装", bg=GLOW, fg="#0B0D10", activebackground=GLOW,
                    relief="flat", bd=0, font=("Microsoft YaHei UI", 10, "bold"))
    btn.place(x=28, y=368, width=140, height=34)

    def do_install():
        btn.configure(state="disabled")
        target = var_dir.get().strip() or default_dir()

        def prog(msg: str) -> None:
            say(msg)

        try:
            install(target, desktop=v_desk.get(), shortcuts=v_desk.get() or v_menu.get(),
                    register_bridge=v_bridge.get(), progress=prog)
        except SystemExit as exc:
            say(f"失败：{exc}")
            btn.configure(state="normal")
            messagebox.showerror(APP_NAME, str(exc))
            return
        except Exception as exc:                   # noqa: BLE001
            log(f"安装异常：{exc}")
            say(f"失败：{exc}")
            btn.configure(state="normal")
            messagebox.showerror(APP_NAME, f"安装失败：{exc}\n详细日志：{log_path()}")
            return

        btn.configure(text="完成")
        if messagebox.askyesno(APP_NAME, "装好了。现在打开密码保险柜吗？"):
            try:
                subprocess.Popen([os.path.join(target, EXE_NAME)], cwd=target)
            except Exception as exc:               # noqa: BLE001
                log(f"启动失败：{exc}")
        root.destroy()

    btn.configure(command=do_install)
    tk.Label(root, text="卸载：控制面板 → 应用和功能 → 密码保险柜（数据会问你留不留）",
             bg=BG, fg=DIM, font=("Microsoft YaHei UI", 8)).place(x=186, y=378)

    root.mainloop()
    return 0


def gui_uninstall(target_dir: str) -> int:
    import tkinter as tk
    from tkinter import messagebox

    # 只有一张确认框：要留数据吗
    root = tk.Tk()
    root.withdraw()
    keep = messagebox.askyesno(
        APP_NAME,
        "要卸载密码保险柜。\n\n你的库和备份在：\n" + data_dir() + "\n\n"
        "「是」= 保留数据（以后重装能接着用）\n「否」= 连库和备份一起删掉",
    )
    root.destroy()
    uninstall(target_dir, keep_data=keep)
    messagebox.showinfo(APP_NAME, "卸载完成。")
    return 0


# ---------------------------------------------------------------- 命令行
def _installed_dir() -> str | None:
    """这个 exe 自己是装在哪个目录的？不是装在某个目录里（比如从下载文件夹直接跑）就返回 None。"""
    try:
        me = os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__)
        here = os.path.dirname(me)
        info = os.path.join(here, "install.json")
        if os.path.exists(info):
            with open(info, encoding="utf-8") as fh:
                t = (json.load(fh) or {}).get("target")
            if t and os.path.normcase(os.path.abspath(t)) == os.path.normcase(here):
                return here
        # install.json 丢了也别放弃：旁边有本体就算装在这一层
        if os.path.exists(os.path.join(here, EXE_NAME)) and os.path.exists(
                os.path.join(here, "uninstall.exe")):
            return here
    except Exception:                                  # noqa: BLE001
        pass
    return None


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # 兼容安装器老习惯：/S 静默、/D=路径（Windows 上常这么传）
    norm: list[str] = []
    for a in argv:
        u = a.upper()
        if u == "/S":
            norm.append("--silent")
        elif u.startswith("/D="):
            norm += ["--dir", a[3:]]
        else:
            norm.append(a)

    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--finish-removal", action="store_true")
    ap.add_argument("--silent", action="store_true")
    ap.add_argument("--dir", dest="target", default=None)
    ap.add_argument("--keep-data", action="store_true")
    ap.add_argument("--purge-data", action="store_true")
    ap.add_argument("--no-desktop", action="store_true")
    ap.add_argument("--no-shortcuts", action="store_true")
    ap.add_argument("--no-bridge", action="store_true")
    ap.add_argument("--version", action="store_true")
    ns = ap.parse_args(norm)

    if ns.version:
        print(VERSION)
        return 0

    if ns.finish_removal:
        return finish_removal(ns.target or _installed_dir() or default_dir(), not ns.purge_data)

    # 从装好的 uninstall.exe 里跑时，装到哪个目录就卸哪个目录：
    # 光看 default_dir() 会把「装到非默认目录」的卸载指到空目录，静默地什么都不删。
    target = ns.target or (_installed_dir() if ns.uninstall else None) or default_dir()
    silent = ns.silent

    if ns.uninstall:
        if silent:
            uninstall(target, keep_data=not ns.purge_data)
            return 0
        return gui_uninstall(target)

    if silent:
        install(target, desktop=not ns.no_desktop, shortcuts=not ns.no_shortcuts,
                register_bridge=not ns.no_bridge)
        return 0
    return gui()


if __name__ == "__main__":
    raise SystemExit(main())
