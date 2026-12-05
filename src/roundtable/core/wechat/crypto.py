"""企业微信回调的签名与加解密（官方 WXBizMsgCrypt 算法，docs/WECHAT.md）。

- 签名：``sha1(把 token、timestamp、nonce、密文 四个字符串排序后拼接)``，十六进制小写。
- 加密：AES-256-CBC，key = base64(EncodingAESKey + "=")（32 字节），IV = key 前 16 字节；
  明文 = 16 字节随机串 + 4 字节网络序长度 + 消息 + 企业 ID，PKCS#7 按 32 字节补齐。
- 解密后核对结尾的企业 ID，不对就拒绝。

纯函数，不联网、不读 key；key 由 ``wecom.py`` 从 ``Secret`` 取出后传进来。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import os
import struct

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

BLOCK = 32


class CryptoError(ValueError):
    """签名不对、密文坏了、企业 ID 对不上。错误文字里不含任何 key 或明文。"""


def signature(token: str, timestamp: str, nonce: str, encrypted: str) -> str:
    joined = "".join(sorted([token, timestamp, nonce, encrypted]))
    return hashlib.sha1(joined.encode("utf-8")).hexdigest()


def _key(aes_key: str) -> bytes:
    if len(aes_key) != 43:
        raise CryptoError("EncodingAESKey 应为 43 个字符")
    try:
        key = base64.b64decode(aes_key + "=")
    except (binascii.Error, ValueError):
        raise CryptoError("EncodingAESKey 格式不对") from None
    if len(key) != 32:
        raise CryptoError("EncodingAESKey 格式不对")
    return key


def _pad(data: bytes) -> bytes:
    n = BLOCK - len(data) % BLOCK
    return data + bytes([n]) * n


def _unpad(data: bytes) -> bytes:
    if not data:
        raise CryptoError("密文为空")
    n = data[-1]
    if n < 1 or n > BLOCK or data[-n:] != bytes([n]) * n:
        raise CryptoError("密文补齐不对")
    return data[:-n]


def encrypt(aes_key: str, corp_id: str, message: str, nonce16: bytes | None = None) -> str:
    """加密一条消息（回调验证的测试和被动回复用）。nonce16 只在测试里指定。"""
    key = _key(aes_key)
    body = message.encode("utf-8")
    rand = nonce16 if nonce16 is not None else os.urandom(16)
    if len(rand) != 16:
        raise CryptoError("随机串必须 16 字节")
    plain = _pad(rand + struct.pack(">I", len(body)) + body + corp_id.encode("utf-8"))
    enc = Cipher(algorithms.AES(key), modes.CBC(key[:16])).encryptor()
    return base64.b64encode(enc.update(plain) + enc.finalize()).decode("ascii")


def decrypt(aes_key: str, corp_id: str, encrypted: str) -> str:
    key = _key(aes_key)
    try:
        raw = base64.b64decode(encrypted, validate=True)
    except (binascii.Error, ValueError):
        raise CryptoError("密文不是 base64") from None
    if not raw or len(raw) % 16:
        raise CryptoError("密文长度不对")
    dec = Cipher(algorithms.AES(key), modes.CBC(key[:16])).decryptor()
    plain = _unpad(dec.update(raw) + dec.finalize())
    if len(plain) < 20:
        raise CryptoError("密文太短")
    (size,) = struct.unpack(">I", plain[16:20])
    body, receiver = plain[20 : 20 + size], plain[20 + size :]
    if len(body) != size:
        raise CryptoError("密文长度不对")
    if not hmac.compare_digest(receiver, corp_id.encode("utf-8")):
        raise CryptoError("企业 ID 对不上")
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        raise CryptoError("消息不是 UTF-8") from None


def verify(token: str, timestamp: str, nonce: str, encrypted: str, given: str) -> None:
    """签名不对时抛 CryptoError（比较用常量时间）。"""
    expect = signature(token, timestamp, nonce, encrypted)
    if not hmac.compare_digest(expect, (given or "").lower()):
        raise CryptoError("签名不对")
