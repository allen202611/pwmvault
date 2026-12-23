"""生成一张开发用自签代码签名证书（PFX + CER），不碰 Windows 证书 API。

为什么要自己生成：这台机器上 New-SelfSignedCertificate 会报
NTE_PROV_TYPE_NOT_DEF（默认 CSP 不可用），改用 Python 的 cryptography
直接造密钥和证书，再让 signtool 去签。

用法：
    python build\\dev_cert.py              # 产出 build\\dev-cert.pfx / build\\dev-cert.cer
    --subject "CN=PwmVault Dev" --password pwmvault
"""
from __future__ import annotations

import argparse
import datetime
import os
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--subject", default="CN=PwmVault Dev")
    ap.add_argument("--password", default="pwmvault")
    ap.add_argument("--out", default=os.path.join(ROOT, "build"))
    args = ap.parse_args()

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.datetime.now(datetime.timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, args.subject.split("CN=")[-1])])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)                       # 自签，自己就是根
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=3650))
        # 不要标成 CA：MSIX 安装时把签名证书当「叶子」，放进本机「受信任人」即可；
        # 标成 CA 反而会要求出现受信任根，非管理员的机器上会 0x800B0109。
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True, content_commitment=False, key_encipherment=False,
                data_encipherment=False, key_agreement=False, key_cert_sign=False,
                crl_sign=False, encipher_only=False, decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CODE_SIGNING]), critical=False)
        .sign(key, hashes.SHA256())
    )

    os.makedirs(args.out, exist_ok=True)
    pfx_path = os.path.join(args.out, "dev-cert.pfx")
    cer_path = os.path.join(args.out, "dev-cert.cer")
    with open(pfx_path, "wb") as fh:
        fh.write(pkcs12.serialize_key_and_certificates(
            name=b"PwmVault Dev", key=key, cert=cert, cas=None,
            encryption_algorithm=serialization.BestAvailableEncryption(args.password.encode()),
        ))
    with open(cer_path, "wb") as fh:
        fh.write(cert.public_bytes(serialization.Encoding.DER))
    print("pfx:", pfx_path)
    print("cer:", cer_path)
    print("subject:", cert.subject.rfc4514_string())
    print("thumbprint:", cert.fingerprint(hashes.SHA256()).hex().upper())
    return 0


if __name__ == "__main__":
    sys.exit(main())
