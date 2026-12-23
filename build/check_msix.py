"""MSIX 包预检：提交商店之前先把能被机器判定的错挑出来。

检查对象是「已经打好的 .msix」或「摊开的 layout 目录」，不装包、不联网。

跑法（仓库根目录）：
    python build\\check_msix.py release\\0.6.0\\PwmVault_0.6.0_x64.msix
    python build\\check_msix.py dist\\msix\\layout

判定分三档：
    [ ok ]   通过
    [warn]   商店审核可能追问，或只影响侧载，不一定拦
    [FAIL]   商店一定收不了 / 装了也跑不起来，退出码 1

每次提交前跑一遍，全绿（或只剩已知 warn）再上传。
"""
from __future__ import annotations

import io
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION_PY = os.path.join(ROOT, "app", "version.py")

NS = {
    "f": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
    "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
    "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities",
    "desktop6": "http://schemas.microsoft.com/appx/manifest/desktop/windows10/6",
}

IDENTITY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{1,48}[A-Za-z0-9]$")
VERSION_RE = re.compile(r"^\d{1,5}(\.\d{1,5}){3}$")
GUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
LANG_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{4})?(-[A-Za-z]{2,3})?$")

REQUIRED_ENTRIES = ("AppxManifest.xml", "AppxBlockMap.xml", "[Content_Types].xml")
LOGO_SIZES = {
    "Assets/StoreLogo.png": (50, 50),
    "Assets/Square44x44Logo.png": (44, 44),
    "Assets/Square150x150Logo.png": (150, 150),
}

results: list[tuple[str, str, str]] = []


def ok(name: str, extra: str = "") -> None:
    results.append(("ok", name, extra))


def warn(name: str, extra: str = "") -> None:
    results.append(("warn", name, extra))


def fail(name: str, extra: str = "") -> None:
    results.append(("FAIL", name, extra))


class Package:
    """把 .msix 或 layout 目录统一成「名字 -> bytes」的读取接口。"""

    def __init__(self, path: str):
        self.path = path
        self.is_zip = os.path.isfile(path)
        self._zip = zipfile.ZipFile(path) if self.is_zip else None
        self._dir = None if self.is_zip else path
        if self.is_zip:
            self.names = [n.lstrip("/") for n in self._zip.namelist() if not n.endswith("/")]
        else:
            self.names = []
            for root, _dirs, files in os.walk(path):
                for f in files:
                    rel = os.path.relpath(os.path.join(root, f), path)
                    self.names.append(rel.replace("\\", "/"))

    def norm(self, name: str) -> str:
        return name.replace("\\", "/").lstrip("/")

    def has(self, name: str) -> bool:
        return self.norm(name) in set(self.names)

    def read(self, name: str) -> bytes:
        n = self.norm(name)
        if self.is_zip:
            return self._zip.read(n)
        with open(os.path.join(self._dir, n.replace("/", os.sep)), "rb") as fh:
            return fh.read()

    def size(self, name: str) -> int:
        n = self.norm(name)
        if self.is_zip:
            return self._zip.getinfo(n).file_size
        return os.path.getsize(os.path.join(self._dir, n.replace("/", os.sep)))

    def close(self) -> None:
        if self._zip:
            self._zip.close()


def read_version() -> str | None:
    if not os.path.exists(VERSION_PY):
        return None
    ns: dict = {}
    with open(VERSION_PY, "r", encoding="utf-8") as fh:
        exec(compile(fh.read(), VERSION_PY, "exec"), ns)
    return str(ns.get("VERSION", ""))


def four_part(v: str) -> str:
    parts = [p for p in str(v).split(".") if p != ""]
    while len(parts) < 4:
        parts.append("0")
    return ".".join(parts[:4])


def png_size(data: bytes) -> tuple[int, int] | None:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as im:
            return im.size
    except Exception:
        return None


def check_structure(pkg: Package) -> None:
    print("\n[1 包结构]")
    missing = [n for n in REQUIRED_ENTRIES if not pkg.has(n)]
    if missing:
        fail("必需文件齐全", f"缺 {missing}")
    else:
        ok("必需文件齐全", "manifest / blockmap / content-types")
    if pkg.has("AppxSignature.p7x"):
        ok("已签名", "AppxSignature.p7x 在包里")
    else:
        warn("未签名", "商店上传时这是正常的（商店代签）；本机侧载要先 --sign")
    pyc = [n for n in pkg.names if "__pycache__" in n or n.endswith(".pyc")]
    if pyc:
        warn("包里有开发残留", f"{len(pyc)} 个 .pyc/__pycache__")
    secrets = [n for n in pkg.names if n.endswith((".pfx", ".pvk"))]
    if secrets:
        fail("包里有私钥文件", str(secrets))
    total = sum(pkg.size(n) for n in pkg.names)
    biggest = max(((pkg.size(n), n) for n in pkg.names), default=(0, ""))
    ok("体积", f"{len(pkg.names)} 个文件，解压后 {total / 1048576:.1f} MB，最大 {biggest[1]} "
             f"{biggest[0] / 1048576:.1f} MB")


def check_manifest(pkg: Package) -> ET.Element | None:
    print("\n[2 清单解析]")
    if not pkg.has("AppxManifest.xml"):
        fail("有 AppxManifest.xml")
        return None
    raw = pkg.read("AppxManifest.xml")
    text = raw.decode("utf-8-sig", errors="replace")
    if text.lstrip().startswith("<?xml"):
        ok("XML 声明在")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        fail("清单能解析", str(e))
        return None
    ok("清单能解析", root.tag.split("}")[-1])
    if "desktop6" in text and "IgnorableNamespaces" not in text:
        warn("desktop6 命名空间未登记 IgnorableNamespaces", "")
    return root


def check_identity(root: ET.Element) -> dict:
    print("\n[3 包身份]")
    ident = root.find("f:Identity", NS)
    info = {}
    if ident is None:
        fail("有 Identity 节点")
        return info
    name = ident.get("Name") or ""
    pub = ident.get("Publisher") or ""
    ver = ident.get("Version") or ""
    arch = ident.get("ProcessorArchitecture") or ""
    info = {"name": name, "publisher": pub, "version": ver, "arch": arch}

    if IDENTITY_RE.match(name) and "." in name and ".." not in name:
        ok("Identity Name 格式", name)
    else:
        fail("Identity Name 格式", f"{name!r}（3–50 位字母数字点横线，要含点，不能有点点）")

    if not pub.startswith("CN=") or len(pub) <= 3:
        fail("Publisher 形态", f"{pub!r}（应为 CN=...）")
    elif GUID_RE.search(pub):
        ok("Publisher 是商店分配的 GUID 主体", pub)
    else:
        warn("Publisher 还是开发身份", f"{pub!r}：提交前必须换成商店给的 CN=<GUID>")

    expected = read_version()
    if VERSION_RE.match(ver):
        ok("版本四段", ver)
    else:
        fail("版本四段", f"{ver!r}（必须 a.b.c.d，每段纯数字）")
    if expected and ver and four_part(expected) != ver:
        fail("版本跟 app/version.py 一致", f"清单 {ver}，代码 {four_part(expected)}")
    elif expected:
        ok("版本跟 app/version.py 一致", ver)
    if arch == "x64":
        ok("架构 x64", arch)
    else:
        warn("架构不是 x64", arch or "（空）")
    return info


def check_properties(root: ET.Element, pkg: Package) -> None:
    print("\n[4 显示信息与图标]")
    props = root.find("f:Properties", NS)
    if props is None:
        fail("有 Properties 节点")
        return
    dn = (props.findtext("f:DisplayName", "", NS) or "").strip()
    pdn = (props.findtext("f:PublisherDisplayName", "", NS) or "").strip()
    logo = (props.findtext("f:Logo", "", NS) or "").strip()
    for label, val in (("DisplayName", dn), ("PublisherDisplayName", pdn)):
        if not val:
            fail(f"{label} 非空")
        elif len(val) > 256:
            fail(f"{label} 长度", f"{len(val)} > 256")
        else:
            ok(f"{label}", val)
    if pdn and re.fullmatch(r"PwmVault( Dev)?", pdn):
        warn("PublisherDisplayName 还是开发名", f"{pdn}：商店要求与注册的发布者名完全一致")

    targets = {}
    if logo:
        targets[logo.replace("\\", "/")] = (50, 50)
    for path, size in LOGO_SIZES.items():
        targets.setdefault(path, size)
    vis = root.find("f:Applications/f:Application/uap:VisualElements", NS)
    if vis is not None:
        for attr in ("Square150x150Logo", "Square44x44Logo"):
            v = (vis.get(attr) or "").strip()
            if v:
                targets[v.replace("\\", "/")] = {
                    "Square150x150Logo": (150, 150), "Square44x44Logo": (44, 44)
                }[attr]

    for path, (w, h) in targets.items():
        if not pkg.has(path):
            fail("图标存在", f"缺 {path}")
            continue
        got = png_size(pkg.read(path))
        if got is None:
            fail("图标是合法 PNG", path)
        elif got != (w, h):
            fail("图标尺寸", f"{path} 是 {got[0]}x{got[1]}，要求 {w}x{h}")
        else:
            ok("图标", f"{path} {w}x{h}")


def check_dependencies(root: ET.Element) -> None:
    print("\n[5 系统依赖与语言]")
    fams = root.findall("f:Dependencies/f:TargetDeviceFamily", NS)
    if not fams:
        fail("有 TargetDeviceFamily")
    for fam in fams:
        if fam.get("Name") != "Windows.Desktop":
            warn("设备族", fam.get("Name") or "")
            continue
        mn = fam.get("MinVersion") or ""
        mx = fam.get("MaxVersionTested") or ""
        ok("设备族 Windows.Desktop", f"Min {mn} / MaxTested {mx}")
        if not re.match(r"^10\.0\.\d{4,5}\.0$", mn):
            warn("MinVersion 形态可疑", mn)
        elif int(mn.split(".")[2]) < 17763:
            warn("MinVersion 偏低", mn)
        if mx and mn and mx < mn:
            fail("MaxVersionTested 不小于 MinVersion", f"{mx} < {mn}")
    langs = [r.get("Language") for r in root.findall("f:Resources/f:Resource", NS)]
    if not langs:
        warn("没有 Resource 语言", "商店要求至少一个语言资源")
    for lang in langs:
        if lang == "x-generate" or LANG_RE.match(lang or ""):
            ok("语言标签", lang)
        else:
            fail("语言标签格式", f"{lang!r}")


def check_apps(root: ET.Element, pkg: Package) -> None:
    print("\n[6 入口程序]")
    apps = root.findall("f:Applications/f:Application", NS)
    if not apps:
        fail("有 Application 节点")
        return
    for app in apps:
        exe = (app.get("Executable") or "").lstrip("\\/")
        ep = app.get("EntryPoint") or ""
        if exe and pkg.has(exe):
            ok("可执行文件在包里", exe)
        else:
            fail("可执行文件在包里", exe or "（空）")
        if ep == "Windows.FullTrustApplication":
            ok("EntryPoint FullTrust", ep)
        else:
            warn("EntryPoint", ep or "（空）")
        vis = app.find("uap:VisualElements", NS)
        if vis is None:
            fail("有 VisualElements")
        else:
            dn = vis.get("DisplayName") or ""
            if not dn:
                fail("VisualElements DisplayName 非空")
            else:
                ok("窗口显示名", dn)
            if not re.match(r"^#?[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$", vis.get("BackgroundColor") or ""):
                warn("BackgroundColor 形态", vis.get("BackgroundColor") or "（空）")


def check_capabilities(root: ET.Element) -> None:
    print("\n[7 能力声明]")
    caps = [c.get("Name") for c in root.findall("f:Capabilities/rescap:Capability", NS)]
    caps += [c.get("Name") for c in root.findall("f:Capabilities/uap:Capability", NS)]
    ok("声明能力", str(caps))
    if "runFullTrust" not in caps:
        fail("有 runFullTrust", "桌面程序必需")
    props = root.find("f:Properties", NS)
    fsv = (props.findtext("desktop6:FileSystemWriteVirtualization", "", NS) or "").strip() \
        if props is not None else ""
    rwv = (props.findtext("desktop6:RegistryWriteVirtualization", "", NS) or "").strip() \
        if props is not None else ""
    if "unvirtualizedResources" in caps:
        warn("用了受限能力 unvirtualizedResources",
             "提审时要在「受限能力」里写理由；商店个人账号不保证批")
        if fsv == "disabled" and rwv == "disabled":
            ok("虚拟化开关与能力一致", "文件+注册表都关了")
        else:
            fail("虚拟化开关与能力不一致", f"file={fsv or '未写'} reg={rwv or '未写'}")
    else:
        ok("没有受限能力", "走默认虚拟化，库会落到包容器里")
        if fsv or rwv:
            fail("没有能力却写了虚拟化开关", f"file={fsv} reg={rwv}")


def check_store_policy(pkg: Package, info: dict) -> None:
    print("\n[8 商店提交前提醒]")
    if info.get("publisher") and not GUID_RE.search(info.get("publisher") or ""):
        warn("身份还没换成商店值", "Publisher 不是 CN=<GUID>")
    ext = [n for n in pkg.names if n.startswith("extension/")]
    if ext:
        ok("扩展随包分发", f"{len(ext)} 个文件，用户需手动「加载已解压的扩展程序」")
    if not any(n.endswith(".txt") or n.endswith(".md") for n in pkg.names):
        warn("包里没有说明文件", "商店不要求，但用户装完找不到入口时无处可查")


def main(argv: list[str]) -> int:
    results.clear()
    target = argv[1] if len(argv) > 1 else os.path.join(ROOT, "dist", "msix", "layout")
    if not os.path.exists(target):
        print(f"找不到 {target}")
        return 2
    print(f"预检：{target}")
    pkg = Package(target)
    try:
        check_structure(pkg)
        root = check_manifest(pkg)
        info = {}
        if root is not None:
            info = check_identity(root)
            check_properties(root, pkg)
            check_dependencies(root)
            check_apps(root, pkg)
            check_capabilities(root)
            check_store_policy(pkg, info)
    finally:
        pkg.close()

    fails = [r for r in results if r[0] == "FAIL"]
    warns = [r for r in results if r[0] == "warn"]
    print("\n" + "=" * 60)
    for level, name, extra in results:
        tag = {"ok": "  [ ok] ", "warn": "  [warn] ", "FAIL": "  [FAIL] "}[level]
        print(tag + name + (f"  {extra}" if extra else ""))
    print("=" * 60)
    print(f"结论：{len(results) - len(fails) - len(warns)} 通过 / {len(warns)} 提醒 / {len(fails)} 失败")
    if fails:
        print("有失败项，先修再提交。")
        return 1
    print("没有硬伤，可以进提审流程。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
