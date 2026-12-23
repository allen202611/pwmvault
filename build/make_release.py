"""打发行包：主程序 → payload.zip → 安装器 → release\\<版本>\\ 一整套。

跑法（仓库根目录）：
    python build\\make_release.py            # 全流程
    python build\\make_release.py --skip-app # 只重打安装器（payload 用上次的）

产出：
    release\\<版本>\\PwmVault-Setup-<版本>.exe  安装器（图形界面，双击就装）
    release\\<版本>\\payload.zip                 程序本体（安装器读它）
    release\\<版本>\\ext\\browser\\              浏览器扩展（手动加载用）
    release\\<版本>\\安装说明.txt
    release\\<版本>\\SHA256SUMS.txt
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build")
DIST = os.path.join(ROOT, "dist", "PwmVault")
WORK = os.path.join(ROOT, "dist", "buildwork")
VERSION_PY = os.path.join(ROOT, "app", "version.py")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def read_version() -> str:
    ns: dict = {}
    with open(VERSION_PY, "r", encoding="utf-8") as fh:
        exec(compile(fh.read(), VERSION_PY, "exec"), ns)
    return str(ns["VERSION"])


def run(cmd: list[str], **kw) -> None:
    print("+", " ".join(cmd))
    p = subprocess.run(cmd, cwd=kw.pop("cwd", ROOT), text=True, **kw)
    if p.returncode != 0:
        raise SystemExit(f"命令失败（{p.returncode}）：{' '.join(cmd)}")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_version_info() -> None:
    run([sys.executable, os.path.join(BUILD, "make_version_info.py")])


def build_extension() -> None:
    run([sys.executable, os.path.join(BUILD, "make_extension.py")])


def build_app() -> None:
    run([sys.executable, "-m", "PyInstaller", "--noconfirm",
         "--distpath", os.path.join(ROOT, "dist"),
         "--workpath", WORK,
         os.path.join(BUILD, "pwmvault.spec")])


def zip_payload(out: str) -> str:
    if not os.path.isdir(DIST):
        raise SystemExit("没有 dist\\PwmVault，先打包主程序")
    tmp = out + ".tmp"
    total = 0
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, _dirs, files in os.walk(DIST):
            for f in files:
                full = os.path.join(root, f)
                rel = os.path.relpath(full, DIST)
                zf.write(full, rel)
                total += 1
    os.replace(tmp, out)
    print(f"payload.zip：{total} 个文件，{os.path.getsize(out) / 1048576:.1f} MB")
    return out


def stage_installer(work: str) -> str:
    """setup.py 里有一个硬编码 VERSION，直接打会把安装记录/卸载项写成旧版本。
    打进 exe 前先复制一份，把 VERSION 换成 app/version.py 里的真值。"""
    import re as _re
    os.makedirs(work, exist_ok=True)
    src = os.path.join(ROOT, "installer", "setup.py")
    dst = os.path.join(work, "setup_build.py")
    with open(src, "r", encoding="utf-8") as fh:
        text = fh.read()
    ver = read_version()
    new, n = _re.subn(r'^VERSION\s*=\s*"[^"]*"', 'VERSION = "%s"' % ver, text, count=1, flags=_re.M)
    if n != 1:
        raise SystemExit("安装器里没找到 VERSION 常量，别硬打")
    with open(dst, "w", encoding="utf-8") as fh:
        fh.write(new)
    return dst


def build_setup(outdir: str) -> str:
    """把 installer\\setup.py 打成一个单文件 exe（无控制台，双击是图形界面）。"""
    name = "PwmVault-Setup"
    work = os.path.join(ROOT, "dist", "setupwork")
    staged = stage_installer(work)
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile",
         "--name", name, "--distpath", os.path.join(ROOT, "dist"),
         "--workpath", work, "--specpath", work,
         "--version-file", os.path.join(BUILD, "setup_version_info.txt"),
         "--icon", os.path.join(BUILD, "pwm.ico"),
         "--add-data", os.path.join(BUILD, "pwm.ico") + ";.",
         "--hidden-import", "winreg",
         "--noupx",
         "--log-level", "WARN",
         os.path.join(work, "setup_build.py")])
    src = os.path.join(ROOT, "dist", name + ".exe")
    if not os.path.exists(src):
        raise SystemExit("安装器没打出来")
    return src


def write_docs(outdir: str, version: str, with_msix: bool = False) -> None:
    text = f"""密码保险柜 {version} 安装说明
====================================

一、装（2 分钟）
  1. 双击 PwmVault-Setup-{version}.exe
  2. 默认装到 %LOCALAPPDATA%\\Programs\\PwmVault，不用管理员权限
  3. 装完桌面/开始菜单会有「密码保险柜」，打开 → 设主密码 → 用

  payload.zip 必须和安装器放在同一个文件夹里，安装器自己会读，不用手动解压。

二、卸载
  控制面板 → 应用和功能 → 密码保险柜 → 卸载
  会问你要不要保留库和备份（默认保留，重装能接着用）。
  数据位置：%LOCALAPPDATA%\\PwmVault

三、浏览器自动填充（可选）
  1. 扩展位置：%LOCALAPPDATA%\\PwmVault\\extension
  2. Chrome/Edge 地址栏输入 chrome://extensions（Edge 是 edge://extensions）
  3. 打开右上角「开发者模式」→「加载已解压的扩展程序」→ 选上面那个文件夹
  4. 打开密码保险柜并解锁，再点网页上的扩展图标，就会列出这个站点匹配的条目
  5. 不用注册、不用管理员：密码保险柜一启动就在本机 127.0.0.1 上等扩展来问
     （默认 47870，被占会自动往后挪；想固定可设 PWM_BRIDGE_PORT）
     从旧版本升级过来的，安装器会自动清掉旧版注册的浏览器桥残留项。

四、从别的密码管理器搬过来
  设置 → 备份与导入 → 从备份导入并合并 → 选浏览器导出的 CSV
  支持 Chrome/Edge、Bitwarden、1Password、LastPass、KeePassXC 导出的表头。
  规则：同站点同账号的跳过，不覆盖你库里已有的密码。

五、日志与排错
  运行日志：%LOCALAPPDATA%\\PwmVault\\logs\\app.log
  崩溃记录：%LOCALAPPDATA%\\PwmVault\\logs\\crash-*.txt
  安装日志：%TEMP%\\PwmVault-setup.log

六、关于签名
  这个版本是自签发的内部版本，Windows 可能提示「未知发布者」，
  点「更多信息 → 仍要运行」即可。不放心可以对着 SHA256SUMS.txt 校验。
"""
    if with_msix:
        text += f"""
七、MSIX 版（可选）
  文件：PwmVault_{version}_x64.msix
  · 从微软商店装的，由微软代签，双击即装、不弹「未知发布者」
  · 这里这份是开发自签，只有把 dev-cert.cer 装进「受信任人」的机器才装得上，
    给别人用请走商店版本
  · 打包与侧载细节见 docs\\MSIX打包与侧载.md
"""
    with open(os.path.join(outdir, "安装说明.txt"), "w", encoding="utf-8-sig", newline="\r\n") as fh:
        fh.write(text)


def write_sums(outdir: str) -> None:
    lines = []
    for name in sorted(os.listdir(outdir)):
        full = os.path.join(outdir, name)
        if os.path.isfile(full) and name != "SHA256SUMS.txt":
            lines.append(f"{sha256(full)}  {name}")
    with open(os.path.join(outdir, "SHA256SUMS.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def main() -> int:
    t0 = time.time()
    ap = argparse.ArgumentParser(description="打发行包")
    ap.add_argument("--skip-app", action="store_true", help="跳过主程序，只重打安装器（payload 用上次的）")
    ap.add_argument("--msix", action="store_true", help="顺带打 MSIX（身份取 build\\store.json）")
    ap.add_argument("--msix-sign", action="store_true", help="MSIX 用开发自签证书签（本机侧载用）")
    ap.add_argument("--no-unvirtualized", action="store_true",
                    help="MSIX 不开 unvirtualizedResources（商店不批受限能力的退路）")
    ap.add_argument("--no-check", action="store_true", help="跳过 MSIX 包预检")
    ap.add_argument("--check", action="store_true", help="显式要求预检（默认就开，加这个只是让命令好读）")
    ap.add_argument("--sdk", default=os.environ.get("WINSDK_BIN"),
                    help="makeappx/signtool 所在目录（Windows SDK bin\\<版本>\\x64）")
    args = ap.parse_args()

    version = read_version()
    outdir = os.path.join(ROOT, "release", version)
    os.makedirs(outdir, exist_ok=True)

    build_version_info()
    build_extension()
    # 图标：有设计稿 build\icon-source.png 就按它出各尺寸和 pwm.ico，没有再退回自绘
    run([sys.executable, os.path.join(BUILD, "make_icon.py")])
    # 打赏入口常量：每次出包都按 build\donate.json 重新生成（摘要跟着变）
    import make_donate

    make_donate.main([])
    if not args.skip_app:
        build_app()

    payload = zip_payload(os.path.join(outdir, "payload.zip"))
    setup_exe = build_setup(outdir)
    shutil.copy2(setup_exe, os.path.join(outdir, f"PwmVault-Setup-{version}.exe"))

    ext_src = os.path.join(ROOT, "ext", "browser")
    ext_dst = os.path.join(outdir, "ext", "browser")
    if os.path.isdir(ext_dst):
        shutil.rmtree(ext_dst, ignore_errors=True)
    shutil.copytree(ext_src, ext_dst)
    shutil.copy2(os.path.join(BUILD, "pwm.ico"), os.path.join(outdir, "ext", "pwm.ico"))

    msix = None
    if args.msix:
        import make_msix

        print("\n打 MSIX…")
        msix = make_msix.build(
            sdk=args.sdk,
            sign_it=args.msix_sign,
            unvirtualized=False if args.no_unvirtualized else None,
            out=os.path.join(outdir, f"PwmVault_{version}_x64.msix"),
            check=not args.no_check,
        )

    write_docs(outdir, version, msix is not None)
    write_sums(outdir)
    print(f"\n完成，用时 {time.time() - t0:.0f} 秒 → {outdir}")
    for name in sorted(os.listdir(outdir)):
        full = os.path.join(outdir, name)
        if os.path.isfile(full):
            print(f"  {name}  {os.path.getsize(full) / 1048576:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
