"""企业微信自建应用（transport ``wecom_app``，docs/WECHAT.md）：发应用消息、验回调、解回调。

- 发：``GET /cgi-bin/gettoken`` 换 access_token（缓存到过期前 5 分钟），
  ``POST /cgi-bin/message/send`` 发文字给 ``to_user`` 一个人；
  token 失效（40014 / 42001）时换新的再发一次。
- 收：回调地址的 GET（验证 URL）和 POST（加密 XML）。先验签名、看时间戳，再解密、核对企业 ID。
- key（企业 ID、应用 Secret、回调 Token、EncodingAESKey）只从 .env 读，包成 ``Secret``；
  只有这个文件调用 ``reveal()``（tests/test_architecture.py 登记过）。外部返回的错误先脱敏、截断。
"""

from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from typing import Any

import httpx

from roundtable.core.config.sections.chat import WeChatRules
from roundtable.core.providers.secrets import KeyRing, Secret, redact
from roundtable.core.wechat import crypto
from roundtable.core.wechat.transport import Inbound, TransportError

MAX_BODY = 64 * 1024  # 回调请求体上限（正常一条不到 2 KB）
TS_WINDOW = 300  # 回调时间戳和服务器时间最多差几秒
TOKEN_MARGIN = 300  # access_token 提前几秒换
EXPIRED = {40014, 42001}  # access_token 不对 / 过期


class WeComError(TransportError):
    """发不出去、回调不对。文字已脱敏，不含 key。"""


__all__ = ["Inbound", "WeComApp", "WeComError", "key_names"]


def key_names(rules: WeChatRules) -> list[str]:
    return [rules.corp_id_env, rules.secret_env, rules.token_env, rules.aes_key_env]


class WeComApp:
    def __init__(
        self,
        rules: WeChatRules,
        keys: KeyRing,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
        state_file: Any = None,  # 这种接法不存登录状态
    ) -> None:
        self.rules = rules
        self._corp: Secret | None = keys.get(rules.corp_id_env)
        self._secret: Secret | None = keys.get(rules.secret_env)
        self._token: Secret | None = keys.get(rules.token_env)
        self._aes: Secret | None = keys.get(rules.aes_key_env)
        self._missing = [n for n in key_names(rules) if not keys.has(n)]
        self._clock = clock
        self._client = httpx.AsyncClient(
            base_url=rules.api_base, timeout=rules.timeout_s, transport=transport
        )
        self._access: tuple[str, float] | None = None  # (token, 过期时刻)

    # ---------- 状态 ----------

    def missing(self) -> list[str]:
        """.env 里还没填的变量名（只有名字）。"""
        return list(self._missing)

    def needs(self) -> list[str]:
        """还缺什么（只有名字）：.env 变量、agent_id、to_user。"""
        lack = list(self._missing)
        if self.rules.agent_id <= 0:
            lack.append("wechat.agent_id")
        if not self.rules.to_user:
            lack.append("wechat.to_user")
        return lack

    def is_owner(self, user: str) -> bool:
        return bool(self.rules.to_user) and user == self.rules.to_user

    def can_receive(self) -> bool:
        return self._corp is not None and self._token is not None and self._aes is not None

    def can_send(self) -> bool:
        r = self.rules
        ready = self._corp is not None and self._secret is not None
        return ready and r.agent_id > 0 and bool(r.to_user)

    def _secrets(self) -> list[str]:
        return [s.reveal() for s in (self._corp, self._secret, self._token, self._aes) if s]

    def _clean(self, text: str) -> str:
        return redact(str(text), self._secrets())[:200]

    # ---------- 发 ----------

    async def _access_token(self, fresh: bool = False) -> str:
        now = self._clock()
        if not fresh and self._access is not None and now < self._access[1]:
            return self._access[0]
        if self._corp is None or self._secret is None:
            raise WeComError("企业 ID 或应用 Secret 没填")
        params = {"corpid": self._corp.reveal(), "corpsecret": self._secret.reveal()}
        data = await self._call("GET", "/cgi-bin/gettoken", params=params)
        token = str(data.get("access_token") or "")
        if not token:
            raise WeComError("没拿到 access_token")
        life = float(data.get("expires_in") or 7200)
        self._access = (token, now + max(60.0, life - TOKEN_MARGIN))
        return token

    async def _call(self, method: str, path: str, **kw: Any) -> dict[str, Any]:
        try:
            resp = await self._client.request(method, path, **kw)
        except httpx.HTTPError as exc:
            raise WeComError(f"连不上企业微信：{type(exc).__name__}") from None
        if resp.status_code != 200:
            raise WeComError(f"企业微信返回 HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError:
            raise WeComError("企业微信返回的不是 JSON") from None
        code = int(data.get("errcode") or 0)
        if code:
            msg = self._clean(data.get("errmsg") or "")
            err = WeComError(f"企业微信错误 {code}：{msg}")
            err.code = code  # type: ignore[attr-defined]
            raise err
        return data

    async def send_text(self, text: str) -> None:
        """发一条文字给 to_user。调用方负责切成不超过 max_chars 的段。"""
        r = self.rules
        if not self.can_send():
            raise WeComError("还不能发：企业 ID、应用 Secret、agent_id 或 to_user 没设")
        body = {
            "touser": r.to_user,
            "msgtype": "text",
            "agentid": r.agent_id,
            "text": {"content": text},
            "safe": 0,
        }
        token = await self._access_token()
        try:
            await self._call(
                "POST", "/cgi-bin/message/send", params={"access_token": token}, json=body
            )
        except WeComError as exc:
            if getattr(exc, "code", None) not in EXPIRED:
                raise
            token = await self._access_token(fresh=True)
            await self._call(
                "POST", "/cgi-bin/message/send", params={"access_token": token}, json=body
            )

    # ---------- 收 ----------

    def _check(self, signature: str, timestamp: str, nonce: str, encrypted: str) -> None:
        if not self.can_receive():
            raise WeComError("回调还没配好")
        try:
            ts = int(timestamp)
        except (TypeError, ValueError):
            raise WeComError("时间戳不对") from None
        if abs(self._clock() - ts) > TS_WINDOW:
            raise WeComError("时间戳过期")
        try:
            crypto.verify(self._token.reveal(), timestamp, nonce, encrypted, signature)  # type: ignore[union-attr]
        except crypto.CryptoError as exc:
            raise WeComError(str(exc)) from None

    def _open(self, encrypted: str) -> str:
        try:
            return crypto.decrypt(self._aes.reveal(), self._corp.reveal(), encrypted)  # type: ignore[union-attr]
        except crypto.CryptoError as exc:
            raise WeComError(str(exc)) from None

    def verify_url(self, signature: str, timestamp: str, nonce: str, echostr: str) -> str:
        """企业微信后台点「保存」时的 GET：验过签名后返回解开的 echostr。"""
        self._check(signature, timestamp, nonce, echostr)
        return self._open(echostr)

    def parse(self, signature: str, timestamp: str, nonce: str, body: bytes) -> Inbound:
        """POST 来的加密 XML → 一条消息。签名、时间戳、企业 ID 任何一样不对都抛 WeComError。"""
        if len(body) > MAX_BODY:
            raise WeComError("请求太大")
        encrypted = _xml_field(body, "Encrypt")
        self._check(signature, timestamp, nonce, encrypted)
        plain = self._open(encrypted).encode("utf-8")
        return Inbound(
            user=_xml_field(plain, "FromUserName", required=False),
            kind=_xml_field(plain, "MsgType", required=False) or "unknown",
            text=_xml_field(plain, "Content", required=False),
            msg_id=_xml_field(plain, "MsgId", required=False),
        )

    async def aclose(self) -> None:
        await self._client.aclose()


def _xml_field(body: bytes, name: str, *, required: bool = True) -> str:
    head = body[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in head:  # 回调从不带 DTD：带了就是来路不对
        raise WeComError("XML 格式不对")
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        raise WeComError("XML 格式不对") from None
    node = root.find(name)
    value = (node.text or "") if node is not None else ""
    if required and not value:
        raise WeComError(f"缺少 {name}")
    return value
