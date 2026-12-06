"""微信通道的官方 ClawBot 接法（docs/WECHAT.md）：后台去拉你发的话，回话带 context_token。"""

from __future__ import annotations

import time

import httpx
from fastapi.testclient import TestClient

from roundtable.api.app import create_app
from roundtable.core.providers.secrets import KeyRing
from roundtable.core.service import RoundtableService
from roundtable.core.wechat.bridge import WeChatBridge
from roundtable.core.wechat.ilink import IlinkStore
from roundtable.core.wechat.transport import NotReady

from ..core.orchestrator.conftest import Env
from ..core.wechat.conftest import echo_params
from ..core.wechat.test_ilink import LOGIN, TOKEN, FakeIlink, user_msg


def service(tmp_path, *, login=True):
    env = Env()
    w = env.config.roundtable.wechat.model_copy(
        update={"enabled": True, "transport": "clawbot", "timeout_s": 1}
    )
    env.rt.config = env.config.model_copy(
        update={"roundtable": env.config.roundtable.model_copy(update={"wechat": w})}
    )
    env.rt.wechat_state = tmp_path / "wechat_ilink.json"
    if login:
        IlinkStore(env.rt.wechat_state).save_login(LOGIN)
    svc = RoundtableService(env.rt)
    fake = FakeIlink()
    svc.use_wechat(
        WeChatBridge(
            env.rt, KeyRing({}), svc.chats.everyone, transport=httpx.MockTransport(fake.handler)
        )
    )
    return svc, fake


def wait_dm(c, room, n, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        data = c.get("/api/chat", params={"room": room}).json()
        if len(data["messages"]) >= n and not data["typing"]:
            return data["messages"]
        time.sleep(0.02)
    raise AssertionError("等不到回应")


def test_round_trip_pull_then_reply_with_context_token(tmp_path):
    svc, fake = service(tmp_path)
    with TestClient(create_app(svc)) as c:
        status = c.get("/api/wechat").json()
        assert status["state"] == "setup" and status["pulls"]
        assert status["needs"] == ["先在微信里给 ClawBot 发一句话"]
        svc.wechat.relay.cursor()
        fake.updates = [
            {"ret": 0, "get_updates_buf": "c1", "msgs": [user_msg("@阿一 在吗")]},
            {"ret": 0, "get_updates_buf": "c2", "msgs": [user_msg("@阿一 在吗")]},  # 重发的同一条
        ]
        assert c.portal.call(svc.wechat_pull) == 1
        user, reply = wait_dm(c, "dm:V1", 2)
        assert user["text"] == "在吗" and reply["author"] == "V1"
        assert c.portal.call(svc.wechat_tick) == 1
        (sent,) = fake.bodies("/sendmessage")
        assert sent["msg"]["context_token"] == "ctx-1"
        assert sent["msg"]["item_list"][0]["text_item"]["text"].startswith("阿一：")
        # 同一条再拉到：不重复交给成员
        assert c.portal.call(svc.wechat_pull) == 0
        time.sleep(0.2)
        assert len(c.get("/api/chat", params={"room": "dm:V1"}).json()["messages"]) == 2
        status = c.get("/api/wechat").json()
        assert status["state"] == "ok" and status["needs"] == [] and status["can_send"]
        assert TOKEN not in str(status)
        # 这种接法没有回调：回调地址一律 403
        assert c.get("/wechat/callback", params=echo_params("x")).status_code == 403


def test_other_people_and_images_and_pause(tmp_path):
    svc, fake = service(tmp_path)
    with TestClient(create_app(svc)) as c:
        fake.updates = [
            {
                "ret": 0,
                "msgs": [
                    user_msg("我是别人", user="other@im.wechat", ctx="ctx-x", mid="o1"),
                    user_msg(items=[{"type": 2, "image_item": {}}], mid="i1"),
                ],
            }
        ]
        assert c.portal.call(svc.wechat_pull) == 1  # 别人的不理；图片回一句提示
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not fake.bodies("/sendmessage"):
            time.sleep(0.02)
        (sent,) = fake.bodies("/sendmessage")
        assert sent["msg"]["item_list"][0]["text_item"]["text"].startswith("现在只能收文字")
        assert sent["msg"]["context_token"] == "ctx-1"  # 用你本人会话的，不用别人的
        c.put("/api/wechat", json={"paused": True})
        fake.updates = [{"ret": 0, "msgs": [user_msg("@阿一 暂停时说的", mid="p1")]}]
        assert c.portal.call(svc.wechat_pull) == 0
        time.sleep(0.2)
        assert c.get("/api/chat", params={"room": "dm:V1"}).json()["messages"] == []


def test_not_logged_in_is_setup_not_error(tmp_path):
    svc, fake = service(tmp_path, login=False)
    with TestClient(create_app(svc)) as c:
        status = c.get("/api/wechat").json()
        assert status["state"] == "setup" and "扫码登录" in status["needs"][0]
        try:
            c.portal.call(svc.wechat_pull)
        except NotReady:
            pass
        else:  # pragma: no cover
            raise AssertionError("没登录应该是 NotReady")
        assert c.portal.call(svc.wechat_tick) == 0 and fake.calls == []


def test_pushes_faster_right_after_you_spoke(tmp_path):
    """实测反馈（2026-12-06）：你刚在微信里说过话时看得勤，成员一回就推；平时还是慢的。"""
    from datetime import timedelta

    svc, _ = service(tmp_path)
    bridge, rules = svc.wechat, svc.rt.config.roundtable.wechat
    assert bridge.interval() == rules.poll_seconds
    bridge.last_received = bridge.now().isoformat(timespec="seconds")
    assert bridge.interval() == rules.hot_seconds < rules.poll_seconds
    long_ago = bridge.now() - timedelta(minutes=rules.hot_minutes + 1)
    bridge.last_received = long_ago.isoformat(timespec="seconds")
    assert bridge.interval() == rules.poll_seconds
