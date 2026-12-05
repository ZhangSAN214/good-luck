"""企业微信自建应用：换 access_token、发消息、token 过期换新、验回调、只认签名对的。不联网。"""

from __future__ import annotations

import json

import httpx
import pytest

from roundtable.core.config.sections.chat import WeChatRules
from roundtable.core.wechat.wecom import WeComApp, WeComError

from .conftest import AES, CORP, ME, NOW, SECRET, TOKEN, callback, echo_params, inner_xml, keyring

RULES = WeChatRules(enabled=True, agent_id=1000002, to_user=ME)


class FakeWeCom:
    """假的企业微信接口：记下每次请求；可以让下一次发消息报 token 过期。"""

    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.tokens = 0
        self.expire_next = False
        self.fail_with: int | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if request.url.path == "/cgi-bin/gettoken":
            self.tokens += 1
            return httpx.Response(
                200, json={"errcode": 0, "access_token": f"T{self.tokens}", "expires_in": 7200}
            )
        if request.url.path == "/cgi-bin/message/send":
            if self.expire_next:
                self.expire_next = False
                return httpx.Response(
                    200, json={"errcode": 42001, "errmsg": "access_token expired"}
                )
            if self.fail_with:
                return httpx.Response(
                    200, json={"errcode": self.fail_with, "errmsg": f"bad {SECRET}"}
                )
            return httpx.Response(200, json={"errcode": 0, "errmsg": "ok"})
        return httpx.Response(404)

    def sent(self) -> list[dict]:
        return [json.loads(r.content) for r in self.calls if r.url.path == "/cgi-bin/message/send"]


def make(rules=RULES, keys=None, clock=lambda: NOW):
    fake = FakeWeCom()
    app = WeComApp(
        rules, keys or keyring(), transport=httpx.MockTransport(fake.handler), clock=clock
    )
    return app, fake


async def test_send_caches_token_and_targets_only_me():
    app, fake = make()
    await app.send_text("克劳德：在吗")
    await app.send_text("克劳德：在吗？")
    assert fake.tokens == 1  # token 缓存
    body = fake.sent()[0]
    assert body == {
        "touser": ME,
        "msgtype": "text",
        "agentid": 1000002,
        "text": {"content": "克劳德：在吗"},
        "safe": 0,
    }
    send = [r for r in fake.calls if r.url.path == "/cgi-bin/message/send"][0]
    assert send.url.params["access_token"] == "T1"
    await app.aclose()


async def test_expired_token_refreshed_once():
    app, fake = make()
    await app.send_text("a")
    fake.expire_next = True
    await app.send_text("b")
    assert fake.tokens == 2 and [b["text"]["content"] for b in fake.sent()] == ["a", "b", "b"]
    await app.aclose()


async def test_errors_are_redacted():
    app, fake = make()
    fake.fail_with = 60020
    with pytest.raises(WeComError) as info:
        await app.send_text("x")
    assert "60020" in str(info.value) and SECRET not in str(info.value)
    await app.aclose()


async def test_cannot_send_without_config():
    app, _ = make(rules=WeChatRules(enabled=True, to_user=ME))  # 没有 agent_id
    assert not app.can_send()
    with pytest.raises(WeComError, match="还不能发"):
        await app.send_text("x")
    app2, _ = make(keys=keyring(WECOM_APP_SECRET=True))
    assert app2.missing() == ["WECOM_APP_SECRET"] and not app2.can_send() and app2.can_receive()
    await app.aclose()
    await app2.aclose()


def test_verify_url_and_parse():
    app, _ = make()
    assert (
        app.verify_url(
            **{
                "signature": (p := echo_params("echo-123"))["msg_signature"],
                "timestamp": p["timestamp"],
                "nonce": p["nonce"],
                "echostr": p["echostr"],
            }
        )
        == "echo-123"
    )
    params, body = callback(inner_xml("@克劳德 在吗"))
    msg = app.parse(params["msg_signature"], params["timestamp"], params["nonce"], body)
    assert (msg.user, msg.kind, msg.text, msg.msg_id) == (ME, "text", "@克劳德 在吗", "1001")


def test_parse_rejects_bad_signature_old_timestamp_and_dtd():
    app, _ = make()
    params, body = callback(inner_xml("hi"), token="wrong-token")
    with pytest.raises(WeComError, match="签名"):
        app.parse(params["msg_signature"], params["timestamp"], params["nonce"], body)
    params, body = callback(inner_xml("hi"), ts=NOW - 3600)
    with pytest.raises(WeComError, match="过期"):
        app.parse(params["msg_signature"], params["timestamp"], params["nonce"], body)
    params, body = callback(inner_xml("hi"))
    evil = b'<!DOCTYPE x [<!ENTITY a "b">]>' + body
    with pytest.raises(WeComError, match="XML"):
        app.parse(params["msg_signature"], params["timestamp"], params["nonce"], evil)
    with pytest.raises(WeComError, match="太大"):
        app.parse(params["msg_signature"], params["timestamp"], params["nonce"], b"x" * 70_000)
    assert TOKEN not in repr(app.__dict__) and AES not in repr(app.__dict__)


def test_not_ready_to_receive():
    app, _ = make(keys=keyring(WECOM_CALLBACK_AES_KEY=True))
    params, body = callback(inner_xml("hi"))
    with pytest.raises(WeComError, match="没配好"):
        app.parse(params["msg_signature"], params["timestamp"], params["nonce"], body)
    assert CORP  # 只为引用
