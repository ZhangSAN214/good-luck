"""微信通道的转发规则（docs/WECHAT.md）：哪些私聊消息推到微信，微信里回的话交给谁。

推（只看成员在私聊里发的消息，群聊、成员之间的私聊都不推）：
- 你在那个私聊里最近一条消息是从微信发的 → 推（你在微信上聊）。
- 你最近一条是在网页上发的、而且就在 ``web_quiet_minutes`` 分钟内 → 不推（你正在网页上看）。
- 其余（她主动找你、睡醒回你、你很久没在网页上说话）→ 推。
- 只推 ``backlog_minutes`` 分钟以内的；第一次打开通道时从现在开始，不补旧消息。

收：开头写「@名字」就交给那位并记住；否则交给最后一位推过来的；都没有时请你先选一位。
你上次回话之后有两位以上推过来、这句又没写 @ 时，先问回给谁，不猜（不调模型）。
问「给谁」时列出带编号的名字，那句话先留着：你回一个数字或名字（不用 @，打错一两个字母也认），
留着的那句就直接交过去，不用重打。

状态存在 ``app_settings``：``wechat:cursor``（推到哪条了）、``wechat:state``（最后是谁、你上次回话后
推过来的有谁、失败次数、收过的消息编号）。同一进程里收发都在事件循环里同步读写，不会两条回调
同时通过去重。只有本模块写。不调用模型、不联网。
"""

from __future__ import annotations

import difflib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from roundtable.core.chat import DM_PREFIX, ChatMember
from roundtable.core.config.sections.chat import WeChatRules

CURSOR_KEY = "wechat:cursor"
STATE_KEY = "wechat:state"
VIA = "wechat"  # 从微信发来的消息在 meta 里记 {"via": "wechat"}
SEEN_MAX = 200  # 记住最近多少个收到的消息编号（企业微信收不到回应会重发）
CONTEXT = 50  # 判断「你最近一条在哪发的」往回看多少条
USER = "user"
SYSTEM = "system"


@dataclass(frozen=True)
class Outgoing:
    msg_id: int
    member: str
    parts: list[str]


@dataclass(frozen=True)
class Route:
    """微信里收到的一句：交给 member（为空时不交），或者直接回 reply（帮助 / 提示）。"""

    member: str | None
    text: str
    reply: str | None = None


@dataclass
class _State:
    last: str | None = None
    since: list[str] = field(default_factory=list)  # 你上次回话之后推过来的成员
    fails: dict[str, int] = field(default_factory=dict)
    seen: list[str] = field(default_factory=list)
    pending: str = ""  # 问「给谁」时留着的那句
    pending_at: str | None = None
    choices: list[str] = field(default_factory=list)  # 问的时候列出的成员（编号对应）


_SEPS = " ：:，,　"


def _at(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def split(text: str, limit: int) -> list[str]:
    """按字数切段，尽量在换行处断开。"""
    text = text.strip()
    parts: list[str] = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        cut = cut if cut > limit // 2 else limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        parts.append(text)
    return parts


class Relay:
    def __init__(
        self,
        repo: Any,
        rules: WeChatRules,
        members: Callable[[], Sequence[ChatMember]],
        now: Callable[[], datetime],
    ) -> None:
        self.repo = repo
        self.rules = rules
        self.members = members
        self.now = now

    # ---------- 状态 ----------

    def _state(self) -> _State:
        raw = self.repo.setting(STATE_KEY)
        data = json.loads(raw) if raw else {}
        return _State(
            last=data.get("last"),
            since=[str(x) for x in data.get("since") or []],
            fails={str(k): int(v) for k, v in (data.get("fails") or {}).items()},
            seen=[str(x) for x in data.get("seen") or []],
            pending=str(data.get("pending") or ""),
            pending_at=data.get("pending_at"),
            choices=[str(x) for x in data.get("choices") or []],
        )

    def _save(self, state: _State) -> None:
        data = {
            "last": state.last,
            "since": state.since,
            "fails": state.fails,
            "seen": state.seen[-SEEN_MAX:],
            "pending": state.pending,
            "pending_at": state.pending_at,
            "choices": state.choices,
        }
        self.repo.set_setting(STATE_KEY, json.dumps(data, ensure_ascii=False))

    def _rooms(self) -> list[str]:
        return [
            r["id"]
            for r in self.repo.chat_rooms()
            if r["kind"] == "dm" and str(r["id"]).startswith(DM_PREFIX)
        ]

    def cursor(self) -> int:
        """推到哪条了。第一次用时从现在的最后一条开始（不补旧消息）。"""
        raw = self.repo.setting(CURSOR_KEY)
        if raw is not None:
            return int(raw)
        top = 0
        for room in self._rooms():
            rows = self.repo.chat_messages(room, limit=1)
            top = max([top, *(int(r["id"]) for r in rows)])
        self.repo.set_setting(CURSOR_KEY, str(top))
        return top

    def last_member(self) -> str | None:
        return self._state().last

    # ---------- 推 ----------

    def _names(self) -> dict[str, str]:
        return {m.id: m.name for m in self.members()}

    def _wanted(self, row: dict[str, Any], context: list[dict[str, Any]]) -> bool:
        if row["author"] in (USER, SYSTEM) or (row["meta"] or {}).get("recalled"):
            return False
        at = _at(row["created_at"])
        now = self.now()
        if at is None or now - at > timedelta(minutes=self.rules.backlog_minutes):
            return False
        mine = [r for r in context if r["author"] == USER and r["id"] < row["id"]]
        if not mine:
            return True
        last = mine[-1]
        if (last["meta"] or {}).get("via") == VIA:
            return True
        said = _at(last["created_at"])
        quiet = timedelta(minutes=self.rules.web_quiet_minutes)
        return said is None or at - said >= quiet

    def _render(self, row: dict[str, Any], names: dict[str, str]) -> list[str]:
        name = names.get(row["author"], row["author"])
        if self.rules.preview == "name_only":
            return [f"{name}{self.rules.name_only_text}"]
        text = str(row["text"] or "").strip() or self.rules.media_placeholder
        head = f"{name}{self.rules.name_sep}"
        return split(head + text, self.rules.max_chars)

    def pending(self) -> list[Outgoing]:
        """该推的消息（按先后）。推完一条调 ``done``，发不出去调 ``failed``。"""
        after = self.cursor()
        names = self._names()
        out: list[Outgoing] = []
        for room in self._rooms():
            new = self.repo.chat_messages(room, after=after, limit=CONTEXT)
            if not new:
                continue
            context = self.repo.chat_messages(room, limit=CONTEXT * 2)
            for row in new:
                if self._wanted(row, context):
                    out.append(Outgoing(int(row["id"]), row["author"], self._render(row, names)))
        out.sort(key=lambda o: o.msg_id)
        if not out:  # 没有要推的：直接把游标挪到最新，下次少扫
            latest = [r for room in self._rooms() for r in self.repo.chat_messages(room, limit=1)]
            top = max([after, *(int(r["id"]) for r in latest)])
            if top > after:
                self.repo.set_setting(CURSOR_KEY, str(top))
        return out

    def done(self, item: Outgoing) -> None:
        state = self._state()
        state.last = item.member
        if item.member not in state.since:
            state.since.append(item.member)
        state.fails.pop(str(item.msg_id), None)
        self._save(state)
        self.repo.set_setting(CURSOR_KEY, str(max(self.cursor(), item.msg_id)))

    def failed(self, item: Outgoing) -> bool:
        """记一次失败；连续失败到 ``max_failures`` 次就跳过这条（返回 True）。"""
        state = self._state()
        key = str(item.msg_id)
        state.fails[key] = state.fails.get(key, 0) + 1
        skip = state.fails[key] >= self.rules.max_failures
        if skip:
            state.fails.pop(key)
        self._save(state)
        if skip:
            self.repo.set_setting(CURSOR_KEY, str(max(self.cursor(), item.msg_id)))
        return skip

    def hold(self, item: Outgoing) -> None:
        """这条没发成、还要再试：游标停在它前面（后面的下次一起重扫）。"""
        self.repo.set_setting(CURSOR_KEY, str(min(self.cursor(), item.msg_id - 1)))

    # ---------- 收 ----------

    def seen(self, msg_id: str) -> bool:
        """收过就返回 True（企业微信没等到回应会重发同一条）；没收过就记下。"""
        if not msg_id:
            return False
        state = self._state()
        if msg_id in state.seen:
            return True
        state.seen.append(msg_id)
        self._save(state)
        return False

    def _roster(self) -> str:
        return "、".join(m.name for m in self.members() if m.available)

    @staticmethod
    def _numbered(members: Sequence[ChatMember]) -> str:
        return "、".join(f"{i} {m.name}" for i, m in enumerate(members, start=1))

    def _match(self, body: str, online: Sequence[ChatMember]) -> tuple[ChatMember, str] | None:
        """body 开头是不是某位的名字（或 id）：先一字不差（不分大小写），再容许打错一两个字母。"""
        keys = sorted(
            ((key, m) for m in online for key in {m.name, m.id} if key),
            key=lambda pair: -len(pair[0]),
        )
        folded = body.casefold()
        for key, member in keys:
            if folded.startswith(key.casefold()):
                return member, body[len(key) :].lstrip(_SEPS)
        token = body
        for i, ch in enumerate(body):
            if ch in _SEPS or ch.isspace():
                token = body[:i]
                break
        if len(token) < 3 or self.rules.fuzzy_cutoff >= 1:
            return None
        table = {key.casefold(): m for key, m in keys}
        close = difflib.get_close_matches(
            token.casefold(), list(table), n=1, cutoff=self.rules.fuzzy_cutoff
        )
        if not close:
            return None
        return table[close[0]], body[len(token) :].lstrip(_SEPS)

    def _pending(self, state: _State) -> str:
        """问「给谁」时留着的那句（过了 pending_minutes 就不算了）。"""
        at = _at(state.pending_at)
        if not state.pending or at is None:
            return ""
        if self.now() - at > timedelta(minutes=self.rules.pending_minutes):
            return ""
        return state.pending

    def _pick(self, member: ChatMember, rest: str) -> Route:
        """你点了这位：有话就交过去；没话但刚才留着一句就交那句；都没有只回「现在和她说话」。"""
        held = self._pending(self._state())
        self._remember(member.id)
        if rest:
            return Route(member.id, rest)
        said = self.rules.switched_text.format(name=member.name)
        if held:
            return Route(member.id, held, said)
        return Route(None, "", said)

    def _ask(self, text: str, choices: Sequence[ChatMember], reply: str) -> Route:
        state = self._state()
        state.pending = text
        state.pending_at = self.now().isoformat(timespec="seconds")
        state.choices = [m.id for m in choices]
        self._save(state)
        return Route(None, text, reply)

    def route(self, text: str) -> Route:
        text = (text or "").strip()
        r = self.rules
        if not text:
            return Route(None, "", None)
        if text in r.help_words:
            return Route(None, text, f"{r.help_text}{self._roster()}")
        online = [m for m in self.members() if m.available]
        by_id = {m.id: m for m in online}
        state = self._state()
        asked = [by_id[m] for m in state.choices if m in by_id] if self._pending(state) else []
        for prefix in r.mention_prefixes:
            if not text.startswith(prefix):
                continue
            body = text[len(prefix) :].lstrip()
            found = self._match(body, online)
            if found:
                return self._pick(*found)
            name = body.split()[0] if body.split() else body
            return self._ask(
                state.pending if asked else "",
                online,
                r.unknown_text.format(name=name) + self._numbered(online),
            )
        if asked:  # 刚问过「给谁」：回数字或名字（不用 @）
            if text.isdigit() and 1 <= int(text) <= len(asked):
                return self._pick(asked[int(text) - 1], "")
            found = self._match(text, online)
            if found and not found[1]:
                return self._pick(found[0], "")
        elif not (state.last and state.last in by_id):  # 还没和谁说话：只写名字也算点名
            found = self._match(text, online)
            if found:
                return self._pick(*found)
        recent = [by_id[m] for m in state.since if m in by_id]
        if len(recent) >= 2:
            listed = "、".join(m.name for m in recent)
            reply = f"{r.ambiguous_text.format(names=listed)}{self._numbered(recent)}"
            return self._ask(text, recent, reply)
        if state.last and state.last in by_id:
            self._remember(state.last)
            return Route(state.last, text)
        return self._ask(text, online, f"{r.no_member_text}{self._numbered(online)}")

    def _remember(self, member: str) -> None:
        """你明确回给了这位：记住她，清掉「上次回话后找过你的人」。"""
        state = self._state()
        state.last = member
        state.since = []
        state.pending, state.pending_at, state.choices = "", None, []
        self._save(state)
