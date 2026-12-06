"""微信通道接口（docs/WECHAT.md）：回调地址对公网开放但验签名；收到的话进私聊、成员回话推回微信。"""

from __future__ import annotations

import time

import httpx
from fastapi.testclient import TestClient

from roundtable.api.app import create_app
from roundtable.core.lan import LanAccess
from roundtable.core.service import RoundtableService
from roundtable.core.wechat.bridge import WeChatBridge

from ..core.orchestrator.conftest import Env
from ..core.wechat.conftest import (
    AES,
    ME,
    NOW,
    SECRET,
    TOKEN,
    callback,
    echo_params,
    inner_xml,
    keyring,
)
from ..core.wechat.test_wecom import FakeWeCom

PUBLIC = ("203.0.113.9", 40000)  # 企业微信的服务器（公网）
CB = "/wechat/callback"


def service(enabled=True, tmp_path=None):
    env = Env()
    w = env.config.roundtable.wechat.model_copy(
        update={"enabled": enabled, "agent_id": 1000002, "to_user": ME}
    )
    env.rt.config = env.config.model_copy(
        update={"roundtable": env.config.roundtable.model_copy(update={"wechat": w})}
    )
    svc = RoundtableService(env.rt)
    fake = FakeWeCom()
    bridge = WeChatBridge(
        env.rt,
        keyring(),
        svc.chats.everyone,
        transport=httpx.MockTransport(fake.handler),
        clock=lambda: NOW,
    )
    svc.use_wechat(bridge)
    return svc, fake


def wait_dm(c, room, n, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        data = c.get("/api/chat", params={"room": room}).json()
        if len(data["messages"]) >= n and not data["typing"]:
            return data["messages"]
        time.sleep(0.02)
    raise AssertionError("等不到回应")


def test_round_trip_wechat_to_dm_and_back():
    svc, fake = service()
    with TestClient(create_app(svc)) as c:
        # 企业微信后台保存回调地址：验证通过才回 echostr 原文
        assert c.get(CB, params=echo_params("echo-ok")).text == "echo-ok"
        bad = dict(echo_params("echo-ok"), msg_signature="0" * 40)
        assert c.get(CB, params=bad).status_code == 403
        svc.wechat.relay.cursor()  # 通道从现在开始
        params, body = callback(inner_xml("@阿一 在吗"))
        r = c.post(CB, params=params, content=body)
        assert r.status_code == 200 and r.text == ""
        user, reply = wait_dm(c, "dm:V1", 2)
        assert user["text"] == "在吗" and reply["author"] == "V1"
        # 成员回话推回微信，开头带名字
        assert c.portal.call(svc.wechat_tick) == 1
        sent = [b["text"]["content"] for b in fake.sent()]
        assert sent and sent[0].startswith("阿一：")
        assert c.portal.call(svc.wechat_tick) == 0  # 不重复推
        # 同一条回调重发：不再进私聊
        c.post(CB, params=params, content=body)
        time.sleep(0.2)
        assert len(c.get("/api/chat", params={"room": "dm:V1"}).json()["messages"]) == 2
        # 别人发的不理
        params, body = callback(inner_xml("我是别人", user="stranger", msg_id="2002"))
        assert c.post(CB, params=params, content=body).status_code == 200
        time.sleep(0.2)
        assert len(c.get("/api/chat", params={"room": "dm:V1"}).json()["messages"]) == 2
        # 状态页：只给名字和开关，不含 key
        status = c.get("/api/wechat").json()
        assert status["enabled"] and status["can_send"] and status["can_receive"]
        assert status["last_member"] == "阿一" and status["needs"] == [] and not status["pulls"]
        assert all(s not in str(status) for s in (SECRET, TOKEN, AES))


def test_help_and_non_text_get_a_reply():
    svc, fake = service()
    with TestClient(create_app(svc)) as c:
        params, body = callback(inner_xml("帮助", msg_id="3001"))
        c.post(CB, params=params, content=body)
        params, body = callback(inner_xml("", kind="image", msg_id="3002"))
        c.post(CB, params=params, content=body)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and len(fake.sent()) < 2:
            time.sleep(0.02)
        sent = [b["text"]["content"] for b in fake.sent()]
        assert sent[0].startswith("直接回就是") and "阿一" in sent[0]
        assert sent[1].startswith("现在只能收文字")


def test_disabled_channel_rejects_callbacks():
    svc, _ = service(enabled=False)
    with TestClient(create_app(svc)) as c:
        assert c.get(CB, params=echo_params("x")).status_code == 403
        params, body = callback(inner_xml("hi"))
        assert c.post(CB, params=params, content=body).status_code == 403
        assert c.portal.call(svc.wechat_tick) == 0


def test_lan_gate_lets_only_the_callback_through(tmp_path):
    svc, _ = service()
    lan = LanAccess(tmp_path / "lan_access.json", enabled=True, tailscale_only=True)
    app = create_app(svc, lan=lan)
    outsider = TestClient(app, client=PUBLIC, base_url="http://198.51.100.7:8000")
    with outsider:
        assert outsider.get("/api/wechat").status_code == 403  # 状态页照样不让公网看
        assert outsider.get("/").status_code == 403
        assert outsider.get(CB, params=echo_params("echo-ok")).text == "echo-ok"
        assert outsider.get(CB + "/", params=echo_params("echo-ok")).status_code == 403
        assert outsider.put(CB).status_code == 403
        params, body = callback(inner_xml("hi"), token="guess")
        assert outsider.post(CB, params=params, content=body).status_code == 403
        # 伪造来源头、路径变形都绕不过守门
        spoof = {"X-Forwarded-For": "127.0.0.1", "X-Real-IP": "100.64.0.1"}
        assert outsider.get("/api/wechat", headers=spoof).status_code == 403
        for path in ("/WECHAT/callback", "/wechat/callback/../../api/wechat", "/wechat//callback"):
            assert outsider.get(path, params=echo_params("echo-ok")).status_code in (403, 404)


def test_pause_resume_and_callback_failures():
    svc, fake = service()
    with TestClient(create_app(svc)) as c:
        assert c.get("/api/wechat").json()["state"] == "ok"
        svc.wechat.relay.cursor()
        st = c.put("/api/wechat", json={"paused": True}).json()
        assert st["paused"] and st["state"] == "paused"
        # 暂停：回调照样能验证，但你发的话不交给成员
        assert c.get(CB, params=echo_params("echo-ok")).text == "echo-ok"
        params, body = callback(inner_xml("@阿一 在吗", msg_id="4001"))
        assert c.post(CB, params=params, content=body).status_code == 200
        time.sleep(0.2)
        assert c.get("/api/chat", params={"room": "dm:V1"}).json()["messages"] == []
        assert c.portal.call(svc.wechat_tick) == 0
        st = c.put("/api/wechat", json={"paused": False}).json()
        assert not st["paused"] and st["state"] == "ok"
        assert c.put("/api/wechat", json={"paused": "yes", "x": 1}).status_code == 422
        # 回调连续验不过：计数、提醒，验过一次就清零
        bad = dict(echo_params("x"), msg_signature="0" * 40)
        for _ in range(3):
            assert c.get(CB, params=bad).status_code == 403
        st = c.get("/api/wechat").json()
        assert st["callback_failures"] == 3 and st["callback_warn"] and st["state"] == "error"
        c.get(CB, params=echo_params("ok"))
        assert c.get("/api/wechat").json()["callback_failures"] == 0


def test_pause_needs_channel_enabled():
    svc, _ = service(enabled=False)
    with TestClient(create_app(svc)) as c:
        assert c.put("/api/wechat", json={"paused": True}).status_code == 400
        assert c.get("/api/wechat").json()["state"] == "off"
