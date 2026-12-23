"""浏览器扩展的身份，由 build/make_extension.py 生成，别手改。

扩展 ID 由公钥算出来；密钥在 build/ext-key.pem，丢了 ID 就变、
用户得重装扩展，所以这把 key 要跟着仓库走。
"""
EXT_ID = "bffmmommeljhnociijlnjcbjmpgllfgn"
HOST_NAME = "com.pwmvault.bridge"
PUBLIC_KEY_B64 = "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAkzGSkFfLWLI4XqlQPx4tvIcwy2LoAtthCRufn9vz+d5bASfhsl4dYmZXeZtxNi6LziRPUIkGgjw7awko7ux5DOpIqKc0qRgIgKv1J5vnPdFqHzOx0ir6prAoV8RB1wcEtaRNtZ9i2OvZUfc2Hh4n0KfuO3ZOC7d3dM+r6UR8lYzh0CHvSSZvAY+YuaJZhWq84AJcx6Uc2o4dm7DOG/3JCg+7huQH5xgEgpCdlmJ5ujc3fd/AFmO/ISZXqcj0bbHSsgXQgdhb1ve91tU7/YhNCS3giBmzXoAXc66C5LGoX87TI6iFxMWdAfpRNsWH84hd5GV50gKKdVNok53ntjcJjQIDAQAB"
ORIGIN = "chrome-extension://bffmmommeljhnociijlnjcbjmpgllfgn/"
