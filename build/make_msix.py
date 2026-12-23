"""把 dist\\PwmVault 打成一个 MSIX 包（给 Microsoft Store 或本地侧载用）。

为什么要有这条路：MSIX 由商店代签，装的时候不弹「未知发布者」，也不需要用户
先跑注册表/命令行；代价是包内程序跑在「打包身份」里，文件/注册表写入默认会被
虚拟化，所以默认显式把两层虚拟化关掉（desktop6 扩展 + unvirtualizedResources
受限能力），让库、备份、日志还是落在 %LOCALAPPDATA%\\PwmVault。

商店身份（Identity Name / Publisher）不再写死在脚本里，而是放在 build\\store.json：
    python build\\make_msix.py --show                          # 看当前身份
    python build\\make_msix.py --set-identity A.B --set-publisher "CN=<GUID>"
    python build\\make_msix.py                                  # 只打包
    python build\\make_msix.py --sign                           # 顺带自签（本机侧载）
    python build\\make_msix.py --sign --install                 # 再装上去
    python build\\make_msix.py --no-unvirtualized               # 商店不批受限能力时的退路
    python build\\make_msix.py --check                          # 打完跑一遍包预检

依赖：makeappx.exe / signtool.exe（Windows SDK 或 NuGet 的
Microsoft.Windows.SDK.BuildTools），路径用 --sdk 指定，或放在 PATH 里。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist", "PwmVault")
BUILD = os.path.join(ROOT, "build")
WORK = os.path.join(ROOT, "dist", "msix")
VERSION_PY = os.path.join(ROOT, "app", "version.py")
ICON = os.path.join(BUILD, "icon-256.png")
PROFILE = os.path.join(BUILD, "store.json")

DEFAULTS = {
    "identity_name": "PwmVault.PasswordVault",
    "publisher": "CN=PwmVault Dev",
    "display_name": "密码保险柜",
    "publisher_display_name": "PwmVault",
    "unvirtualized_resources": True,
    "min_version": "10.0.19041.0",
    "max_version_tested": "10.0.22621.0",
}

# 清单模板。{virtualization_props} / {restricted_capability} 由 unvirtualized_resources 决定，
# 其余值都来自 build\\store.json 与 app\\version.py，避免身份散落在多处。
MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<Package
    xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
    xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
    xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
    xmlns:desktop6="http://schemas.microsoft.com/appx/manifest/desktop/windows10/6"
    IgnorableNamespaces="uap rescap desktop6">

  <Identity Name="{identity}" Publisher="{publisher}"
            Version="{version}" ProcessorArchitecture="x64" />

  <Properties>
    <DisplayName>{display_name}</DisplayName>
    <PublisherDisplayName>{publisher_display_name}</PublisherDisplayName>
    <Logo>Assets\\StoreLogo.png</Logo>
{virtualization_props}  </Properties>

  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="{min_version}"
                        MaxVersionTested="{max_version_tested}" />
  </Dependencies>

  <Resources>
    <Resource Language="zh-CN" />
  </Resources>

  <Applications>
    <Application Id="PwmVault" Executable="PwmVault.exe"
                 EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements DisplayName="{display_name}" Description="{description}"
                          BackgroundColor="#14161A"
                          Square150x150Logo="Assets\\Square150x150Logo.png"
                          Square44x44Logo="Assets\\Square44x44Logo.png" />
    </Application>
  </Applications>

  <Capabilities>
    <rescap:Capability Name="runFullTrust" />
{restricted_capability}  </Capabilities>
</Package>
"""

VIRT_PROPS = (
    "    <!-- 关掉文件/注册表虚拟化：库、备份、日志照旧写 %LOCALAPPDATA%\\PwmVault -->\n"
    "    <desktop6:FileSystemWriteVirtualization>disabled</desktop6:FileSystemWriteVirtualization>\n"
    "    <desktop6:RegistryWriteVirtualization>disabled</desktop6:RegistryWriteVirtualization>\n"
)

RESTRICTED_CAP = (
    "    <!-- 受限能力：只为了「库/备份/日志仍写 %LOCALAPPDATA%\\PwmVault」这一件事，"
    "提审时要一并说明理由 -->\n"
    '    <rescap:Capability Name="unvirtualizedResources" />\n'
)

ASSETS = {
    "StoreLogo.png": (50, 50),
    "Square44x44Logo.png": (44, 44),
    "Square150x150Logo.png": (150, 150),
    "Wide310x150Logo.png": (310, 150),
}


def read_version() -> str:
    ns: dict = {}
    with open(VERSION_PY, "r", encoding="utf-8") as fh:
        exec(compile(fh.read(), VERSION_PY, "exec"), ns)
    return str(ns["VERSION"])


def load_profile(path: str | None = None) -> dict:
    """读 build\\store.json，缺字段用默认值补，未知字段原样保留。"""
    cfg = dict(DEFAULTS)
    p = path or PROFILE
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        for k, v in data.items():
            if k.startswith("_"):
                continue
            cfg[k] = v
    return cfg


def save_profile(cfg: dict, path: str | None = None) -> None:
    p = path or PROFILE
    out = {k: cfg[k] for k in cfg if not k.startswith("_")}
    out["_comment"] = ("商店身份参数。注册 Partner Center 后，把 identity_name / publisher / "
                       "publisher_display_name 改成商店给的值（也可用 --set-identity/--set-publisher 写回）。")
    out["_note"] = ("publisher 必须是商店分配证书主体的原样字符串，"
                    "形如 CN=01234567-89ab-cdef-0123-456789abcdef，少一个字符都会被拒。")
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def four_part(version: str) -> str:
    parts = [p for p in str(version).split(".") if p != ""]
    while len(parts) < 4:
        parts.append("0")
    return ".".join(parts[:4])


def render_manifest(cfg: dict, version: str) -> str:
    """按 profile 生成 AppxManifest.xml 正文（纯函数，方便测试与预检复用）。"""
    unvirt = bool(cfg.get("unvirtualized_resources", True))
    return MANIFEST.format(
        identity=cfg["identity_name"],
        publisher=cfg["publisher"],
        version=four_part(version),
        display_name=cfg["display_name"],
        publisher_display_name=cfg["publisher_display_name"],
        description="本地密码保险柜，数据只在自己电脑上",
        min_version=cfg.get("min_version", DEFAULTS["min_version"]),
        max_version_tested=cfg.get("max_version_tested", DEFAULTS["max_version_tested"]),
        virtualization_props=VIRT_PROPS if unvirt else "",
        restricted_capability=RESTRICTED_CAP if unvirt else "",
    )


def find_tool(name: str, sdk: str | None) -> str:
    if sdk:
        for sub in ("x64", ""):
            p = os.path.join(sdk, sub, name) if sub else os.path.join(sdk, name)
            if os.path.exists(p):
                return p
        raise SystemExit(f"{sdk} 里没有 {name}")
    found = shutil.which(name)
    if found:
        return found
    raise SystemExit(f"找不到 {name}：用 --sdk 指到 Windows SDK 的 bin\\<版本>\\x64 目录")


def run(cmd: list[str]) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd))
    p = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
    if p.returncode != 0:
        print(p.stdout[-2000:])
        print(p.stderr[-2000:])
        raise SystemExit(f"命令失败（{p.returncode}）：{cmd[0]}")
    if p.stdout.strip():
        print(p.stdout.strip()[-1500:])
    return p


def make_assets(outdir: str) -> None:
    from PIL import Image

    os.makedirs(outdir, exist_ok=True)
    src = Image.open(ICON).convert("RGBA")
    for name, (w, h) in ASSETS.items():
        canvas = Image.new("RGBA", (w, h), (20, 22, 26, 255))
        scale = min(w / src.width, h / src.height)
        size = (max(1, int(src.width * scale)), max(1, int(src.height * scale)))
        img = src.resize(size, Image.LANCZOS)
        canvas.paste(img, ((w - size[0]) // 2, (h - size[1]) // 2), img)
        path = os.path.join(outdir, name)
        canvas.save(path, "PNG")
        print("  asset", name, f"{w}x{h}")


def build_layout(cfg: dict, version: str) -> str:
    """按 MSIX 要求的目录结构摊开：根放清单和 Assets，程序本体原样搬进去。"""
    layout = os.path.join(WORK, "layout")
    if os.path.isdir(layout):
        shutil.rmtree(layout, ignore_errors=True)
    os.makedirs(layout)

    print("铺资产…")
    make_assets(os.path.join(layout, "Assets"))

    print("搬程序本体…")
    for name in os.listdir(DIST):
        src = os.path.join(DIST, name)
        dst = os.path.join(layout, name)
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)

    print("放浏览器扩展…")
    ext_dst = os.path.join(layout, "extension")
    shutil.copytree(os.path.join(ROOT, "ext", "browser"), ext_dst)
    shutil.copy2(os.path.join(BUILD, "pwm.ico"), os.path.join(layout, "extension", "pwm.ico"))

    readme = os.path.join(ROOT, "docs", "使用说明.md")
    if os.path.exists(readme):
        shutil.copy2(readme, os.path.join(layout, "使用说明.md"))

    print("写清单…")
    with open(os.path.join(layout, "AppxManifest.xml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render_manifest(cfg, version))
    return layout


def pack(layout: str, out: str, sdk: str | None) -> str:
    makeappx = find_tool("makeappx.exe", sdk)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    run([makeappx, "pack", "/d", layout, "/p", out, "/o", "/nv"])
    return out


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_cert() -> str:
    """开发自签证书：交给 build\\dev_cert.py 生成（Windows 自带 API 在这台机器上会
    报 NTE_PROV_TYPE_NOT_DEF）。证书必须是「叶子」不是 CA，否则侧载时非要受信任根。"""
    pfx = os.path.join(BUILD, "dev-cert.pfx")
    if os.path.exists(pfx):
        return pfx
    run([sys.executable, os.path.join(BUILD, "dev_cert.py")])
    if not os.path.exists(pfx):
        raise SystemExit("证书没生成出来")
    return pfx


def sign(msix: str, sdk: str | None) -> None:
    signtool = find_tool("signtool.exe", sdk)
    pfx = ensure_cert()
    run([signtool, "sign", "/fd", "SHA256", "/f", pfx, "/p", "pwmvault", msix])


def install(msix: str, identity: str = DEFAULTS["identity_name"]) -> None:
    """侧载：证书必须先进本机「受信任人」，这步要管理员；装完用 AppsFolder 的 AUMID 起。"""
    cer = os.path.join(BUILD, "dev-cert.cer")
    ps = (
        "$ErrorActionPreference='Stop';"
        f"Get-AppxPackage -Name '{identity}' | Remove-AppxPackage -ErrorAction SilentlyContinue;"
        "Add-AppxPackage -Path '" + msix + "' -ForceApplicationShutdown;"
        f"Get-AppxPackage -Name '{identity}' | Select-Object Name,Version,PackageFullName | Format-List"
    )
    p = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       text=True, capture_output=True)
    print(p.stdout.strip()[-2000:])
    if p.returncode != 0:
        print(p.stderr.strip()[-2000:])
        print("提示：证书要先进本机受信任人（管理员）——")
        print(f"  certutil -f -addstore TrustedPeople {cer}")
        raise SystemExit("安装失败")


def run_check(msix: str) -> int:
    """调 build\\check_msix.py 做包预检。"""
    p = subprocess.run([sys.executable, os.path.join(BUILD, "check_msix.py"), msix],
                       text=True, capture_output=True)
    print(p.stdout.strip()[-4000:])
    if p.returncode != 0:
        print(p.stderr.strip()[-2000:])
    return p.returncode


def default_out(version: str) -> str:
    return os.path.join(ROOT, "release", version, f"PwmVault_{version}_x64.msix")


def build(identity: str | None = None, publisher: str | None = None,
          sdk: str | None = None, sign_it: bool = False, install_it: bool = False,
          unvirtualized: bool | None = None, out: str | None = None,
          check: bool = False, profile: str | None = None) -> str:
    """给 make_release.py 复用的入口：返回 msix 路径。"""
    cfg = load_profile(profile)
    if identity:
        cfg["identity_name"] = identity
    if publisher:
        cfg["publisher"] = publisher
    if unvirtualized is not None:
        cfg["unvirtualized_resources"] = bool(unvirtualized)

    if not os.path.isdir(DIST):
        raise SystemExit("没有 dist\\PwmVault，先跑 build\\make_release.py")

    version = read_version()
    layout = build_layout(cfg, version)
    target = out or default_out(version)
    pack(layout, target, sdk)
    print(f"MSIX：{target}  {os.path.getsize(target) / 1048576:.1f} MB")
    print(f"身份：{cfg['identity_name']} / {cfg['publisher']}"
          f"{'' if cfg.get('unvirtualized_resources') else ' / 已开虚拟化'}")
    print(f"SHA256：{sha256(target)}")
    if check:
        rc = run_check(target)
        if rc != 0:
            raise SystemExit("包预检没过，别提交")
    if sign_it:
        sign(target, sdk)
    if install_it:
        install(target, cfg["identity_name"])
    return target


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--identity", help="覆盖 Identity Name")
    ap.add_argument("--publisher", help="覆盖 Publisher（CN=...）")
    ap.add_argument("--profile", default=None, help="身份文件，默认 build\\store.json")
    ap.add_argument("--set-identity", help="把 Identity Name 写回身份文件后退出")
    ap.add_argument("--set-publisher", help="把 Publisher 写回身份文件后退出")
    ap.add_argument("--show", action="store_true", help="打印当前身份后退出")
    ap.add_argument("--no-unvirtualized", action="store_true",
                    help="不开 unvirtualizedResources（商店不批受限能力时的退路）")
    ap.add_argument("--sdk", default=os.environ.get("WINSDK_BIN"))
    ap.add_argument("--out", default=None, help="输出路径，默认 release\\<版本>\\PwmVault_<版本>_x64.msix")
    ap.add_argument("--sign", action="store_true", help="用开发自签证书签名")
    ap.add_argument("--install", action="store_true", help="打包后立刻侧载安装")
    ap.add_argument("--check", action="store_true", help="打包后跑包预检")
    args = ap.parse_args()

    if args.show:
        cfg = load_profile(args.profile)
        for k in DEFAULTS:
            print(f"{k:26} {cfg.get(k)}")
        return 0

    if args.set_identity or args.set_publisher:
        cfg = load_profile(args.profile)
        if args.set_identity:
            cfg["identity_name"] = args.set_identity
        if args.set_publisher:
            cfg["publisher"] = args.set_publisher
        save_profile(cfg, args.profile)
        print(f"已写入 {args.profile or PROFILE}")
        print(f"  identity_name = {cfg['identity_name']}")
        print(f"  publisher     = {cfg['publisher']}")
        if not args.set_identity or not args.set_publisher:
            print("提示：商店值要成对填，另一个还空着就别急着提交。")
        return 0

    build(identity=args.identity, publisher=args.publisher, sdk=args.sdk,
          sign_it=args.sign, install_it=args.install,
          unvirtualized=False if args.no_unvirtualized else None,
          out=args.out, check=args.check, profile=args.profile)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
