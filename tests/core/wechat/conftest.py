"""微信通道测试的公用小工具：假 key（字符串拼接生成，避免被密钥扫描误报）、加密好的回调。"""

from __future__ import annotations

from roundtable.core.providers.secrets import KeyRing, Secret
from roundtable.core.wechat import crypto

CORP = "ww" + "testcorp0001"
SECRET = "app" + "-secret-" + "x" * 20
TOKEN = "tok" + "en" + "Abc123"
AES = "abcdefghijklmnopqrstuvwxyz" + "0123456789" + "ABCDEFG"  # 43 个字符
ME = "fan"
NOW = 1_765_000_000


def keyring(**drop: bool) -> KeyRing:
    values = {
        "WECOM_CORP_ID": CORP,
        "WECOM_APP_SECRET": SECRET,
        "WECOM_CALLBACK_TOKEN": TOKEN,
        "WECOM_CALLBACK_AES_KEY": AES,
    }
    return KeyRing({k: Secret(v) for k, v in values.items() if not drop.get(k)})


def inner_xml(text: str, *, user: str = ME, kind: str = "text", msg_id: str = "1001") -> str:
    return (
        f"<xml><ToUserName><![CDATA[{CORP}]]></ToUserName>"
        f"<FromUserName><![CDATA[{user}]]></FromUserName><CreateTime>{NOW}</CreateTime>"
        f"<MsgType><![CDATA[{kind}]]></MsgType><Content><![CDATA[{text}]]></Content>"
        f"<MsgId>{msg_id}</MsgId><AgentID>1000002</AgentID></xml>"
    )


def callback(plain: str, *, ts: int = NOW, nonce: str = "n1", token: str = TOKEN):
    """返回 (查询参数, 请求体)：和企业微信 POST 来的一样。"""
    enc = crypto.encrypt(AES, CORP, plain)
    sig = crypto.signature(token, str(ts), nonce, enc)
    body = (
        f"<xml><ToUserName><![CDATA[{CORP}]]></ToUserName>"
        f"<Encrypt><![CDATA[{enc}]]></Encrypt><AgentID><![CDATA[1000002]]></AgentID></xml>"
    ).encode()
    return {"msg_signature": sig, "timestamp": str(ts), "nonce": nonce}, body


def echo_params(echo: str, *, ts: int = NOW, nonce: str = "n2"):
    enc = crypto.encrypt(AES, CORP, echo)
    sig = crypto.signature(TOKEN, str(ts), nonce, enc)
    return {"msg_signature": sig, "timestamp": str(ts), "nonce": nonce, "echostr": enc}
