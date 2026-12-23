"""TOTP 算法自测（RFC 6238 附录 B 的官方向量 + 边界）：python tests_ui/test_totp.py"""

import os
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(_ROOT, "app"))

import totp  # noqa: E402

# RFC 6238 的测试密钥：ASCII "12345678901234567890" → base32
SEC = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"

# 1) 官方 8 位向量
vec = [(59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"),
       (1234567890, "89005924"), (2000000000, "69279037"), (20000000000, "65353130")]
for ts, want in vec:
    got = totp.code_at(SEC, ts, digits=8)
    assert got == want, (ts, got, want)
print("1 RFC 6238 官方 6 组向量全对 OK")

# 2) 6 位就是取后 6 位
assert totp.code_at(SEC, 59) == "287082", totp.code_at(SEC, 59)
print("2 6 位码 = 后六位 OK")

# 3) 30 秒一换、边界那一秒换
a = totp.code_at(SEC, 1020)
b = totp.code_at(SEC, 1049)
c = totp.code_at(SEC, 1050)
assert a == b and b != c, (a, b, c)
print("3 同一 30 秒内不变、跨到下一格就变 OK")

# 4) 密钥容忍：空格 / 连字符 / 小写 / 尾部 =
for messy in ["gezd gnbv gy3t qojq gezd gnbv gy3t qojq",
              "GEZD-GNBV-GY3T-QOJQ-GEZD-GNBV-GY3T-QOJQ",
              SEC + "===="]:
    assert totp.code_at(messy, 59, digits=8) == "94287082", messy
print("4 密钥容忍空格/连字符/小写/补位 OK")

# 5) otpauth:// URI
uri = f"otpauth://totp/ACME:me@x.com?secret={SEC}&issuer=ACME&digits=8&period=30"
assert totp.parse_secret(uri) == SEC, totp.parse_secret(uri)
assert totp.code_at(uri, 59, digits=8) == "94287082"
print("5 otpauth:// URI 能用 OK")

# 6) now_code 的剩余秒数在 1..30
code, left = totp.now_code(SEC)
assert len(code) == 6 and code.isdigit()
assert 1 <= left <= 30, left
print("6 now_code：", totp.spaced(code), "剩", left, "秒 OK")

# 7) 垃圾输入不炸
for bad in ["", "   ", "HELLO123", "ABC", "otpauth://totp/x?nothing=1",
            None, "A" * 200]:
    assert totp.is_valid_secret(bad) is False, bad
    assert totp.now_code(bad) == ("", 0), bad
print("7 垃圾输入一律 False / 空码，不抛异常 OK")

# 8) 显示格式
assert totp.spaced("123456") == "123 456"
assert totp.spaced("12345678") == "1234 5678"
print("8 分组显示 OK")

print("\n全部通过")
