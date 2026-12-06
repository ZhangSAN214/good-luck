"""微信官方 ClawBot（iLink）：长轮询收、带 context_token 发、登录过期、登录状态文件。不联网。"""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from roundtable.core.config.sections.chat import WeChatRules
from roundtable.core.providers.secrets import KeyRing
from roundtable.core.wechat.ilink import (
    ClawBot,
    IlinkError,
    IlinkStore,
    message_text,
)
from roundtable.core.wechat.transport import NotReady

RULES = WeChatRules(enabled=True, transport="clawbot", timeout_s=1)
TOKEN = "ilink" + "-bot-" + "token-" + "x" * 12
ME = "me123@im.wechat"
BOT = "bot456@im.bot"
BASE = "https://node7.weixin.qq.com"
LOGIN = {"bot_token": TOKEN, "baseurl": BASE, "ilink_bot_id": BOT, "ilink_user_id": ME}


def user_msg(text="在吗", *, user=ME, ctx="ctx-1", mid="m1", items=None):
    return {
        "message_id": mid,
        "from_user_id": user,
        "to_user_id": BOT,
        "message_type": 1,
        "message_state": 2,
        "context_token": ctx,
        "item_list": items or [{"type": 1, "text_item": {"text": text}}],
    }


class FakeIlink:
    """假的 iLink 服务器：按顺序给 getupdates 的回应，记下每次请求。"""

    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.updates: list[dict] = []
        self.send_reply: dict = {}
        self.timeout_next = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        path = request.url.path
        if path.endswith("/getupdates"):
            if self.timeout_next:
                self.timeout_next = False
                raise httpx.ReadTimeout("hold", request=request)
            data = self.updates.pop(0) if self.updates else {"ret": 0, "msgs": []}
            return httpx.Response(200, json=data)
        if path.endswith("/sendmessage"):
            return httpx.Response(200, json=self.send_reply)
        if path.endswith("/msg/notifystart"):
            return httpx.Response(200, json={"ret": 0})
        return httpx.Response(404)

    def bodies(self, suffix: str) -> list[dict]:
        return [json.loads(r.content) for r in self.calls if r.url.path.endswith(suffix)]

    def requests(self, suffix: str) -> list[httpx.Request]:
        return [r for r in self.calls if r.url.path.endswith(suffix)]


def make(tmp_path, *, login=True):
    path = tmp_path / "wechat_ilink.json"
    if login:
        IlinkStore(path).save_login(LOGIN)
    fake = FakeIlink()
    bot = ClawBot(RULES, KeyRing({}), transport=httpx.MockTransport(fake.handler), state_file=path)
    return bot, fake, path


async def test_not_logged_in_needs_scan_and_does_not_call_api(tmp_path):
    bot, fake, _ = make(tmp_path, login=False)
    assert bot.needs() == ["扫码登录（roundtable wechat-login）"]
    assert not bot.can_send() and not bot.can_receive()
    with pytest.raises(NotReady):
        await bot.poll()
    with pytest.raises(IlinkError, match="扫码登录"):
        await bot.send_text("hi")
    assert fake.calls == []
    await bot.aclose()


async def test_poll_reads_messages_saves_cursor_and_context(tmp_path):
    bot, fake, path = make(tmp_path)
    assert bot.needs() == ["先在微信里给 ClawBot 发一句话"]  # 登录了但还没有 context_token
    fake.updates = [
        {
            "ret": 0,
            "get_updates_buf": "cur-1",
            "longpolling_timeout_ms": 35000,
            "msgs": [
                user_msg("@阿一 在吗"),
                {**user_msg("我是 bot 自己"), "message_type": 2},  # bot 自己发的不要
                user_msg("别人", user="other@im.wechat", ctx="ctx-other", mid="m2"),
                user_msg(items=[{"type": 2, "image_item": {}}], mid="m3"),
            ],
        }
    ]
    msgs = await bot.poll()
    assert [(m.user, m.kind, m.text, m.msg_id) for m in msgs] == [
        (ME, "text", "@阿一 在吗", "m1"),
        ("other@im.wechat", "text", "别人", "m2"),
        (ME, "image", "", "m3"),
    ]
    assert bot.is_owner(ME) and not bot.is_owner("other@im.wechat")
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["get_updates_buf"] == "cur-1" and saved["context_token"] == "ctx-1"  # 别人的不记
    assert saved["bot_token"] == TOKEN and bot.needs() == [] and bot.can_send()
    # 请求：走登录给的 baseurl，带 token、随机 UIN、版本号；先 notifystart 一次
    (start,) = fake.requests("/msg/notifystart")
    (req,) = fake.requests("/getupdates")
    assert (
        str(req.url).startswith(BASE + "/ilink/bot/getupdates") and start.url.host == req.url.host
    )
    assert req.headers["Authorization"] == f"Bearer {TOKEN}"
    assert req.headers["AuthorizationType"] == "ilink_bot_token"
    assert req.headers["iLink-App-ClientVersion"] == "132102"
    assert base64.b64decode(req.headers["X-WECHAT-UIN"]).decode().isdigit()
    body = json.loads(req.content)
    assert body["get_updates_buf"] == "" and body["base_info"]["channel_version"] == "2.4.6"
    # 下一次带上游标；超时算空结果，游标不动
    fake.timeout_next = True
    assert await bot.poll() == []
    assert await bot.poll() == []
    assert [b["get_updates_buf"] for b in fake.bodies("/getupdates")] == ["", "cur-1", "cur-1"]
    assert len(fake.requests("/msg/notifystart")) == 1
    await bot.aclose()


async def test_send_needs_context_token_and_full_payload(tmp_path):
    bot, fake, _ = make(tmp_path)
    with pytest.raises(IlinkError, match="先在微信里"):
        await bot.send_text("主动找你")
    fake.updates = [{"ret": 0, "get_updates_buf": "c", "msgs": [user_msg()]}]
    await bot.poll()
    await bot.send_text("克劳德：在的")
    await bot.send_text("克劳德：怎么啦")
    first, second = fake.bodies("/sendmessage")
    msg = first["msg"]
    assert msg["to_user_id"] == ME and msg["from_user_id"] == ""
    assert msg["message_type"] == 2 and msg["message_state"] == 2
    assert msg["context_token"] == "ctx-1"
    assert msg["item_list"] == [{"type": 1, "text_item": {"text": "克劳德：在的"}}]
    assert msg["client_id"].startswith("openclaw-weixin-")
    assert msg["client_id"] != second["msg"]["client_id"]  # 每条一个新的
    assert first["base_info"]["channel_version"] == "2.4.6"
    await bot.aclose()


async def test_session_expired_stops_until_new_login(tmp_path):
    bot, fake, path = make(tmp_path)
    fake.updates = [{"ret": -14, "errmsg": f"session expired {TOKEN}"}]
    with pytest.raises(NotReady):
        await bot.poll()
    assert json.loads(path.read_text(encoding="utf-8"))["expired"] is True
    assert "登录过期" in bot.needs()[0] and not bot.can_send()
    n = len(fake.calls)
    with pytest.raises(NotReady):  # 过期后不再打接口
        await bot.poll()
    assert len(fake.calls) == n
    # 另一个进程重新扫码登录：自动接上，旧游标清掉
    IlinkStore(path).save_login({**LOGIN, "bot_token": TOKEN + "new"})
    fake.updates = [{"ret": 0, "msgs": []}]
    assert await bot.poll() == []
    assert fake.requests("/getupdates")[-1].headers["Authorization"] == f"Bearer {TOKEN}new"
    assert json.loads(fake.requests("/getupdates")[-1].content)["get_updates_buf"] == ""
    await bot.aclose()


async def test_errors_are_redacted_and_send_failure_raises(tmp_path):
    bot, fake, _ = make(tmp_path)
    fake.updates = [{"ret": 0, "msgs": [user_msg()]}, {"errcode": 500, "errmsg": f"bad {TOKEN}"}]
    await bot.poll()
    with pytest.raises(IlinkError) as info:
        await bot.poll()
    assert "500" in str(info.value) and TOKEN not in str(info.value)
    fake.send_reply = {"ret": -2, "errmsg": "param"}
    with pytest.raises(IlinkError, match="-2"):
        await bot.send_text("x")
    assert TOKEN not in repr(bot.__dict__)
    await bot.aclose()


def test_store_keeps_login_from_disk_and_clears(tmp_path):
    path = tmp_path / "wechat_ilink.json"
    a, b = IlinkStore(path), IlinkStore(path)
    a.save_login(LOGIN)
    a.update(get_updates_buf="c1", context_token="x")
    b.save_login({**LOGIN, "bot_token": "new"})  # 重新扫码：游标和 context_token 清掉
    assert b.load() == {**LOGIN, "bot_token": "new"}
    assert a.update(get_updates_buf="c2")["bot_token"] == "new"  # 服务不会把新登录冲掉
    a.clear()
    assert a.load() == {} and not path.exists()
    path.write_text("not json", encoding="utf-8")
    assert a.load() == {}
    memory = IlinkStore(None)
    memory.save_login(LOGIN)
    assert memory.update(context_token="t")["context_token"] == "t"


def test_message_text_kinds():
    assert message_text(user_msg("你好")) == ("text", "你好")
    two = [{"type": 1, "text_item": {"text": "看"}}, {"type": 1, "text_item": {"text": "这个"}}]
    assert message_text(user_msg(items=two)) == ("text", "看这个")
    assert message_text(user_msg(items=[{"type": 3, "voice_item": {}}])) == ("voice", "")
    mixed = [{"type": 2, "image_item": {}}, {"type": 1, "text_item": {"text": "这张图"}}]
    assert message_text(user_msg(items=mixed)) == ("text", "这张图")
    assert message_text({"item_list": []}) == ("unknown", "")
