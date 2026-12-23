"""生成/刷新浏览器扩展的身份：固定扩展 ID + 本机桥的注册清单模板。

为什么要固定 ID：Chrome 的 native messaging 白名单里写的是
`chrome-extension://<32位ID>/`，ID 一变就得重装扩展。ID 由 manifest 里的
`key`（公钥）算出来，所以这把密钥必须一直留着 —— 丢了就只能换 ID、
让用户重装一次扩展。

跑法：
    python build/make_extension.py            # 有 key 就复用，没有就生成
输出：
    ext\\browser\\manifest.json    里的 "key" 字段
    app\\extinfo.py                EXT_ID / PUBLIC_KEY_B64
    build\\native_host_template.json 里 {EXE} 待安装时替换成真实路径
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = os.path.join(ROOT, "build", "ext-key.pem")
MANIFEST = os.path.join(ROOT, "ext", "browser", "manifest.json")
EXTINFO = os.path.join(ROOT, "app", "extinfo.py")
TEMPLATE = os.path.join(ROOT, "build", "native_host_template.json")
HOST_NAME = "com.pwmvault.bridge"


def load_or_make_key():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    if os.path.exists(KEY):
        with open(KEY, "rb") as fh:
            priv = serialization.load_pem_private_key(fh.read(), password=None)
    else:
        priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = priv.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
        with open(KEY, "wb") as fh:
            fh.write(pem)
        print("新生成扩展密钥：", KEY)
    pub = priv.public_key().public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return pub


def ext_id(pub_der: bytes) -> str:
    h = hashlib.sha256(pub_der).hexdigest()[:32]
    return "".join(chr(ord("a") + int(ch, 16)) for ch in h)


def main() -> int:
    pub = load_or_make_key()
    b64 = base64.b64encode(pub).decode("ascii")
    eid = ext_id(pub)

    with open(MANIFEST, "r", encoding="utf-8") as fh:
        man = json.load(fh)
    man["key"] = b64
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    with open(EXTINFO, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('"""浏览器扩展的身份，由 build/make_extension.py 生成，别手改。\n\n')
        fh.write("扩展 ID 由公钥算出来；密钥在 build/ext-key.pem，丢了 ID 就变、\n")
        fh.write("用户得重装扩展，所以这把 key 要跟着仓库走。\n")
        fh.write('"""\n')
        fh.write(f'EXT_ID = "{eid}"\n')
        fh.write(f'HOST_NAME = "{HOST_NAME}"\n')
        fh.write(f'PUBLIC_KEY_B64 = "{b64}"\n')
        fh.write(f'ORIGIN = "chrome-extension://{eid}/"\n')

    tpl = {
        "name": HOST_NAME,
        "description": "密码保险柜 本机桥（只在本机管道上答站点匹配）",
        "path": "{EXE}",
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{eid}/"],
    }
    with open(TEMPLATE, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(tpl, fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print("扩展 ID：", eid)
    print("origin ：", tpl["allowed_origins"][0])
    print("清单模板：", TEMPLATE)
    return 0


if __name__ == "__main__":
    sys.exit(main())


