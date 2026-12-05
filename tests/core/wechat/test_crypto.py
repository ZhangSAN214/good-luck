"""企业微信回调的签名与加解密（官方算法，tests 用固定随机串核对来回一致）。"""

from __future__ import annotations

import base64

import pytest

from roundtable.core.wechat import crypto

from .conftest import AES, CORP, TOKEN


def test_round_trip_and_fixed_layout():
    enc = crypto.encrypt(AES, CORP, "你好 hello", nonce16=b"0123456789abcdef")
    assert crypto.decrypt(AES, CORP, enc) == "你好 hello"
    raw = base64.b64decode(enc)
    assert len(raw) % 32 == 0  # PKCS#7 按 32 字节补齐
    # 同样的随机串加密结果固定；不同随机串结果不同
    assert enc == crypto.encrypt(AES, CORP, "你好 hello", nonce16=b"0123456789abcdef")
    assert enc != crypto.encrypt(AES, CORP, "你好 hello", nonce16=b"fedcba9876543210")


def test_signature_is_sorted_sha1():
    import hashlib

    parts = ["b", "a", "d", "c"]
    expect = hashlib.sha1(b"abcd").hexdigest()
    assert crypto.signature(*parts) == expect
    crypto.verify("b", "a", "d", "c", expect.upper())  # 大小写不敏感
    with pytest.raises(crypto.CryptoError, match="签名"):
        crypto.verify("b", "a", "d", "c", "0" * 40)


def test_wrong_corp_or_tampered_cipher_rejected():
    enc = crypto.encrypt(AES, CORP, "hi")
    with pytest.raises(crypto.CryptoError, match="企业 ID"):
        crypto.decrypt(AES, "ww-other", enc)
    raw = bytearray(base64.b64decode(enc))
    raw[-1] ^= 0xFF
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt(AES, CORP, base64.b64encode(bytes(raw)).decode())
    for bad in ("", "不是base64", base64.b64encode(b"short").decode()):
        with pytest.raises(crypto.CryptoError):
            crypto.decrypt(AES, CORP, bad)


def test_bad_aes_key():
    with pytest.raises(crypto.CryptoError, match="43"):
        crypto.encrypt("short", CORP, "x")
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt("!" * 43, CORP, "AAAA")


def test_errors_never_echo_secrets():
    enc = crypto.encrypt(AES, CORP, "hi")
    try:
        crypto.decrypt(AES, "ww-other", enc)
    except crypto.CryptoError as exc:
        assert AES not in str(exc) and TOKEN not in str(exc) and CORP not in str(exc)
