"""微信通道的转发规则：推哪些私聊消息、你在微信里回的话交给谁。不联网、不调模型。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from roundtable.core.chat import ChatMember
from roundtable.core.config.sections.chat import WeChatRules
from roundtable.core.storage.repository import iso
from roundtable.core.wechat.relay import Relay, split

from ..orchestrator.conftest import Env

T = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
MEMBERS = [
    ChatMember("V1", "阿一", "m1", True),
    ChatMember("V2", "阿二", "m2", True),
    ChatMember("V3", "阿三", "m3", False),  # 现在不可用
]


class Clock:
    def __init__(self) -> None:
        self.t = T

    def __call__(self) -> datetime:
        return self.t


def setup(rules: WeChatRules | None = None, members=None):
    members = members or MEMBERS
    repo = Env().rt.repo
    for mid, name in (("V1", "阿一"), ("V2", "阿二")):
        repo.ensure_chat_room(f"dm:{mid}", kind="dm", title=name)
    clock = Clock()
    relay = Relay(repo, rules or WeChatRules(enabled=True), lambda: members, clock)
    return repo, relay, clock


def say(repo, room, author, text, minutes_ago=0.0, meta=None):
    at = iso(T - timedelta(minutes=minutes_ago))
    return repo.add_chat_message(room, author, text, meta=meta, created_at=at)["id"]


def texts(relay):
    return [p for o in relay.pending() for p in o.parts]


def test_first_use_starts_from_now():
    repo, relay, _ = setup()
    say(repo, "dm:V1", "V1", "以前的话", minutes_ago=1)
    assert relay.pending() == []  # 第一次打开通道不补旧消息
    say(repo, "dm:V1", "V1", "我想你啦")
    assert texts(relay) == ["阿一：我想你啦"]


def test_web_activity_suppresses_but_wechat_and_reach_do_not():
    repo, relay, _ = setup()
    relay.cursor()
    # 你 2 分钟前在网页上说过话：她回你不推
    say(repo, "dm:V1", "user", "在网页上聊", minutes_ago=2)
    say(repo, "dm:V1", "V1", "网页上回你")
    # 你 20 分钟前在网页上说过话，她现在主动找你：推
    say(repo, "dm:V2", "user", "很久以前", minutes_ago=20)
    say(repo, "dm:V2", "V2", "你在干嘛呀")
    assert texts(relay) == ["阿二：你在干嘛呀"]
    # 你从微信回的：她回你就推（哪怕刚说过）
    say(repo, "dm:V1", "user", "微信上说", minutes_ago=1, meta={"via": "wechat"})
    say(repo, "dm:V1", "V1", "收到～")
    assert "阿一：收到～" in texts(relay)


def test_skips_user_system_group_recalled_and_backlog():
    repo, relay, _ = setup()
    relay.cursor()
    say(repo, "dm:V1", "system", "系统消息")
    say(repo, "dm:V1", "V1", "撤回了", meta={"recalled": True})
    say(repo, "main", "V1", "群里的话")
    say(repo, "dm:V1", "V1", "停机前说的", minutes_ago=45)
    assert relay.pending() == []


def test_media_placeholder_and_long_split():
    rules = WeChatRules(enabled=True, max_chars=60)
    repo, relay, _ = setup(rules)
    relay.cursor()
    say(repo, "dm:V1", "V1", "", meta={"media": [{"id": "x", "kind": "image"}]})
    say(repo, "dm:V2", "V2", "啊" * 130)
    out = relay.pending()
    assert out[0].parts == ["阿一：[图片或表情，回圆桌看]"]
    assert len(out[1].parts) == 3 and all(len(p) <= 60 for p in out[1].parts)
    assert out[1].parts[0].startswith("阿二：")


def test_split_prefers_newlines():
    assert split("第一行第二行\n" + "x" * 8, 10) == ["第一行第二行", "x" * 8]
    assert split("abcdefghij" * 2, 10) == ["abcdefghij", "abcdefghij"]
    assert split("  ", 10) == []


def test_done_failed_and_hold_move_the_cursor():
    repo, relay, _ = setup(WeChatRules(enabled=True, max_failures=2))
    relay.cursor()
    first = say(repo, "dm:V1", "V1", "一")
    say(repo, "dm:V1", "V1", "二")
    a, b = relay.pending()
    assert a.msg_id == first
    # 第一条发失败：停在它前面，下次两条都还在
    assert relay.failed(a) is False
    relay.hold(a)
    assert [o.msg_id for o in relay.pending()] == [a.msg_id, b.msg_id]
    # 再失败一次就跳过
    assert relay.failed(a) is True
    assert [o.msg_id for o in relay.pending()] == [b.msg_id]
    relay.done(b)
    assert relay.pending() == [] and relay.last_member() == "V1"


def test_route_mentions_last_member_and_help():
    repo, relay, _ = setup()
    r = relay.route("在吗")
    assert r.member is None and "阿一" in r.reply and "阿三" not in r.reply  # 还没人找过你
    r = relay.route("@阿二 今天考完了")
    assert (r.member, r.text) == ("V2", "今天考完了")
    assert relay.route("那就好").member == "V2"  # 记住了
    r = relay.route("＠V1：晚安")  # 全角 @、用 id、带冒号
    assert (r.member, r.text) == ("V1", "晚安")
    r = relay.route("@阿二")
    assert r.member is None and "阿二" in r.reply and relay.last_member() == "V2"
    r = relay.route("@阿三 你好")  # 不可用的不能找：说没找到，列出能找的
    assert r.member is None and "阿三" in r.reply and "1 阿一" in r.reply
    assert relay.route("那就好").member == "V2"  # 没换人
    assert relay.route("帮助").reply.startswith("直接回就是")
    assert relay.route("   ").member is None


def test_seen_dedupes_resent_callbacks():
    repo, relay, _ = setup()
    assert relay.seen("m1") is False and relay.seen("m1") is True
    assert relay.seen("") is False


def test_name_only_preview_hides_text():
    repo, relay, _ = setup(WeChatRules(enabled=True, preview="name_only"))
    relay.cursor()
    say(repo, "dm:V1", "V1", "不想让锁屏看到的话")
    (item,) = relay.pending()
    assert item.parts == ["阿一发来一条新消息（直接回复就是回她，正文回圆桌看）"]


def test_two_members_since_last_reply_asks_instead_of_guessing():
    repo, relay, _ = setup()
    relay.cursor()
    say(repo, "dm:V1", "V1", "在吗")
    say(repo, "dm:V2", "V2", "睡了没")
    for item in relay.pending():
        relay.done(item)
    r = relay.route("刚下课")  # 两位都找过你、没写 @：先问
    assert r.member is None and "阿一、阿二" in r.reply
    r = relay.route("@阿二 刚下课")
    assert r.member == "V2"
    assert relay.route("你呢").member == "V2"  # 选过一次就不再问
    # 之后只有阿一又找你：直接回给她
    say(repo, "dm:V1", "V1", "我也下课啦")
    for item in relay.pending():
        relay.done(item)
    assert relay.route("好巧").member == "V1"


def test_asking_who_keeps_the_sentence_and_accepts_number_or_bare_name():
    """实测反馈（2026-12-06）：问「给谁」之后回数字或名字就行，刚才那句不用重打。"""
    repo, relay, _ = setup()
    r = relay.route("在吗")
    assert r.member is None and "1 阿一、2 阿二" in r.reply
    r = relay.route("2")
    assert (r.member, r.text) == ("V2", "在吗") and "阿二" in r.reply  # 留着的那句交过去
    assert relay.route("吃了吗").member == "V2"
    assert relay.route("1").member == "V2"  # 没在问的时候，数字就是普通话

    repo2, relay2, _ = setup()
    relay2.route("在吗")
    r = relay2.route("阿一")  # 不写 @
    assert (r.member, r.text) == ("V1", "在吗")


def test_bare_name_and_typos():
    repo, relay, _ = setup(members=[ChatMember("VA", "Claude", "m", True), MEMBERS[1]])
    r = relay.route("claude 你好")  # 还没和谁说话：只写名字也算点名，不分大小写
    assert (r.member, r.text) == ("VA", "你好")
    r = relay.route("@cluade 在吗")  # 打错字母也认
    assert (r.member, r.text) == ("VA", "在吗")
    r = relay.route("@cluade")
    assert r.member is None and "Claude" in r.reply
    r = relay.route("@zzzzzz 在吗")
    assert r.member is None and "zzzzzz" in r.reply
    assert relay.route("claude 是谁").text == "claude 是谁"  # 已经在和她说话：名字开头的是普通话


def test_pending_sentence_expires():
    repo, relay, clock = setup()
    relay.route("在吗")
    clock.t += timedelta(minutes=11)
    r = relay.route("@阿一")
    assert r.member is None and "阿一" in r.reply  # 太久了，不再补交那句
