"""从 app/version.py 生成 PyInstaller 的版本资源文件，免得两处版本号漂移。

用法：python build/make_version_info.py
产物：build/version_info.txt（打包时由 pwmvault.spec 引用，写进 exe 的"属性"里）
"""
from __future__ import annotations

import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

from version import COMPANY, PRODUCT, VERSION, VERSION_TUPLE  # noqa: E402

TPL = """# 由 build\\make_version_info.py 生成，别手改。
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={tup},
    prodvers={tup},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('080404B0', [
        StringStruct('CompanyName', '{company}'),
        StringStruct('FileDescription', '{desc}'),
        StringStruct('FileVersion', '{ver4}'),
        StringStruct('InternalName', '{internal}'),
        StringStruct('LegalCopyright', '{copy}'),
        StringStruct('OriginalFilename', '{filename}'),
        StringStruct('ProductName', '{product}'),
        StringStruct('ProductVersion', '{version}'),
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
"""


def render(*, desc: str, internal: str, filename: str, copy: str) -> str:
    tup = "(" + ", ".join(str(n) for n in VERSION_TUPLE) + ")"
    return TPL.format(tup=tup, company=COMPANY, product=PRODUCT, desc=desc,
                      internal=internal, filename=filename, copy=copy,
                      version=VERSION,
                      ver4=".".join(str(n) for n in VERSION_TUPLE))


def main() -> int:
    out = os.path.join(ROOT, "build", "version_info.txt")
    io.open(out, "w", encoding="utf-8", newline="\n").write(render(
        desc=f"{PRODUCT} - 本机加密密码库",
        internal="PwmVault",
        filename="PwmVault.exe",
        copy="PwmVault",
    ))
    print("ok", out, "version", VERSION, VERSION_TUPLE)

    # 安装器也要有自己的版本资源，否则属性页里一片空白
    out2 = os.path.join(ROOT, "build", "setup_version_info.txt")
    io.open(out2, "w", encoding="utf-8", newline="\n").write(render(
        desc=f"{PRODUCT} 安装程序",
        internal="PwmVault-Setup",
        filename="PwmVault-Setup.exe",
        copy="PwmVault",
    ))
    print("ok", out2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
