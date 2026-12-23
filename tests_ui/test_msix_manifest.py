"""MSIX 清单与包预检契约。

三件事要对得上：
  1. build\\store.json 里的身份能原样进清单（不再写死脚本）
  2. 清单里的版本、入口、虚拟化开关跟 app\\version.py 和产品设计一致
  3. build\\check_msix.py 能真的挑出坏包（否则预检就是摆设）

不装包、不联网，只跑纯函数和临时 zip。

用法：python tests_ui/test_msix_manifest.py
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
sys.path.insert(0, os.path.join(ROOT, "build"))

from version import VERSION  # noqa: E402

NS = {
    "f": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
    "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
    "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities",
    "desktop6": "http://schemas.microsoft.com/appx/manifest/desktop/windows10/6",
}


def load_module(name: str):
    path = os.path.join(ROOT, "build", name + ".py")
    spec = importlib.util.spec_from_file_location("pwmvault_build_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def check(name, cond, extra=""):
    print(("  [ ok] " if cond else "  [FAIL] ") + name + (f"  {extra}" if extra else ""))
    if not cond:
        raise SystemExit(f"失败：{name}")


ms = load_module("make_msix")
cm = load_module("check_msix")

print("\n[1 身份来自 build\\store.json，不是写死的]")
profile_path = os.path.join(ROOT, "build", "store.json")
check("store.json 存在", os.path.exists(profile_path))
with open(profile_path, "r", encoding="utf-8") as fh:
    raw = json.load(fh)
cfg = ms.load_profile()
check("identity_name 读得到", cfg["identity_name"] == raw["identity_name"], cfg["identity_name"])
check("publisher 读得到", cfg["publisher"] == raw["publisher"], cfg["publisher"])
tmpdir = tempfile.mkdtemp(prefix="pwm-store-")
try:
    alt = os.path.join(tmpdir, "store.json")
    shutil.copy2(profile_path, alt)
    cfg2 = ms.load_profile(alt)
    cfg2["identity_name"] = "Example.App"
    cfg2["publisher"] = "CN=00000000-0000-0000-0000-000000000000"
    ms.save_profile(cfg2, alt)
    back = ms.load_profile(alt)
    check("save/load 往返", back["identity_name"] == "Example.App" and back["publisher"].startswith("CN=0"))
    check("注释字段不落回配置", "_comment" not in {k for k in back if not k.startswith("_")})
    missing = os.path.join(tmpdir, "nope.json")
    d = ms.load_profile(missing)
    check("缺文件时回落默认值", d["identity_name"] == ms.DEFAULTS["identity_name"])
    check("four_part 补零", ms.four_part("1.2") == "1.2.0.0" and ms.four_part(VERSION) == VERSION + ".0")
finally:
    shutil.rmtree(tmpdir, ignore_errors=True)

print("\n[2 清单正文]")
xml = ms.render_manifest(cfg, VERSION)
root = ET.fromstring(xml)
check("根是 Package", root.tag.endswith("Package"))
ident = root.find("f:Identity", NS)
check("Identity 用配置值", ident.get("Name") == cfg["identity_name"], ident.get("Name"))
check("Publisher 用配置值", ident.get("Publisher") == cfg["publisher"], ident.get("Publisher"))
check("版本四段跟 version.py 一致", ident.get("Version") == VERSION + ".0", ident.get("Version"))
check("架构 x64", ident.get("ProcessorArchitecture") == "x64")
props = root.find("f:Properties", NS)
caps = [c.get("Name") for c in root.findall("f:Capabilities/rescap:Capability", NS)]
check("有 runFullTrust", "runFullTrust" in caps)
check("默认关文件虚拟化",
      (props.findtext("desktop6:FileSystemWriteVirtualization", "", NS) or "").strip() == "disabled")
check("默认关注册表虚拟化",
      (props.findtext("desktop6:RegistryWriteVirtualization", "", NS) or "").strip() == "disabled")
check("默认带受限能力", "unvirtualizedResources" in caps)
check("DisplayName 用配置值", (props.findtext("f:DisplayName", "", NS) or "") == cfg["display_name"])

cfg_virt = dict(cfg)
cfg_virt["unvirtualized_resources"] = False
root_v = ET.fromstring(ms.render_manifest(cfg_virt, VERSION))
props_v = root_v.find("f:Properties", NS)
caps_v = [c.get("Name") for c in root_v.findall("f:Capabilities/rescap:Capability", NS)]
check("退路模式不声明受限能力", "unvirtualizedResources" not in caps_v, caps_v)
check("退路模式不写虚拟化开关",
      not (props_v.findtext("desktop6:FileSystemWriteVirtualization", "", NS) or "").strip())

print("\n[3 打包脚本口径]")
script = open(os.path.join(ROOT, "build", "make_msix.py"), "r", encoding="utf-8").read()
for needle, label in (
    ("makeappx", "用 makeappx 打包"),
    ("signtool", "用 signtool 签名"),
    ("dev_cert.py", "证书交给 dev_cert.py 生成"),
    ("check_msix.py", "打完能调预检"),
    ("store.json", "身份读 store.json"),
    ('"extension"', "顺带把扩展目录塞进包"),
    ("VERSION_PY", "版本号只从 version.py 取"),
):
    check(label, needle in script)
check("没有写死 Identity 常量", 'DEFAULT_IDENTITY = "PwmVault.PasswordVault"' not in script)
rel = open(os.path.join(ROOT, "build", "make_release.py"), "r", encoding="utf-8").read()
check("make_release 能一条命令出 MSIX", "--msix" in rel and "make_msix" in rel)
check("make_release 默认跑预检", "check=not args.no_check" in rel)
check("校验和最后算（含 msix）", rel.index("write_sums(outdir)") > rel.index("make_msix.build"))

print("\n[4 预检能挑坏包]")


def make_pkg(path: str, manifest: str, exe: bool = True, assets: bool = True,
             with_blockmap: bool = True) -> None:
    from PIL import Image

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("AppxManifest.xml", manifest)
        if with_blockmap:
            zf.writestr("AppxBlockMap.xml", "<BlockMap/>")
            zf.writestr("[Content_Types].xml", "<Types/>")
        if exe:
            zf.writestr("PwmVault.exe", b"MZ")
        if assets:
            for name, (w, h) in (("Assets/StoreLogo.png", (50, 50)),
                                 ("Assets/Square44x44Logo.png", (44, 44)),
                                 ("Assets/Square150x150Logo.png", (150, 150))):
                buf = io.BytesIO()
                Image.new("RGBA", (w, h), (20, 22, 26, 255)).save(buf, "PNG")
                zf.writestr(name, buf.getvalue())


def run_check(path: str) -> int:
    import contextlib

    with contextlib.redirect_stdout(io.StringIO()):
        return cm.main(["check_msix.py", path])


pkgdir = tempfile.mkdtemp(prefix="pwm-pkg-")
try:
    good = os.path.join(pkgdir, "good.msix")
    make_pkg(good, ms.render_manifest(cfg, VERSION))
    check("好包通过", run_check(good) == 0)

    bad_name = dict(cfg)
    bad_name["identity_name"] = "bad name..x"
    p = os.path.join(pkgdir, "bad_name.msix")
    make_pkg(p, ms.render_manifest(bad_name, VERSION))
    check("坏 Identity Name 被拦", run_check(p) == 1)

    p = os.path.join(pkgdir, "no_exe.msix")
    make_pkg(p, ms.render_manifest(cfg, VERSION), exe=False)
    check("缺可执行文件被拦", run_check(p) == 1)

    p = os.path.join(pkgdir, "no_assets.msix")
    make_pkg(p, ms.render_manifest(cfg, VERSION), assets=False)
    check("缺图标被拦", run_check(p) == 1)

    p = os.path.join(pkgdir, "no_blockmap.msix")
    make_pkg(p, ms.render_manifest(cfg, VERSION), with_blockmap=False)
    check("缺 blockmap 被拦", run_check(p) == 1)

    p = os.path.join(pkgdir, "old_ver.msix")
    older = dict(cfg)
    p_manifest = ms.render_manifest(older, "0.0.1")
    make_pkg(p, p_manifest)
    check("版本跟代码不一致被拦", run_check(p) == 1)

    # 能力声明与开关不一致：有开关没能力
    mixed = ms.render_manifest(dict(cfg, unvirtualized_resources=False), VERSION)
    mixed = mixed.replace("<Properties>", "<Properties>\n    <desktop6:FileSystemWriteVirtualization>"
                                            "disabled</desktop6:FileSystemWriteVirtualization>")
    p = os.path.join(pkgdir, "mixed.msix")
    make_pkg(p, mixed)
    check("开关与能力不一致被拦", run_check(p) == 1)
finally:
    shutil.rmtree(pkgdir, ignore_errors=True)

print("\n[5 证书脚本口径]")
cert_src = open(os.path.join(ROOT, "build", "dev_cert.py"), "r", encoding="utf-8").read()
check("叶子证书（ca=False）", "BasicConstraints(ca=False" in cert_src)
check("带代码签名 EKU", "CODE_SIGNING" in cert_src)
check("默认主体 CN=PwmVault Dev", '"CN=PwmVault Dev"' in cert_src)

print("\n全部通过")
