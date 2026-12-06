"""微信通道的总开关（docs/WECHAT.md）：后台每隔几秒把该推的私聊消息发到微信；
收到你在微信发的话（企业微信走回调，官方 ClawBot 由后台长轮询去拉），交给对应成员
（由 service 发进私聊）。

只接受你本人发来的消息（各接法自己认人），别人发的一律不理。

暂停（网页卡片的开关，``app_settings`` 的 ``wechat:paused``）：不推、收到的话也不交给成员，
回调 URL 验证照常通过（换设置时不用先恢复）。回调连续验不过（签名 / 解密失败）计数，
给网页和 doctor 提醒「Token / EncodingAESKey 可能换了」。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any

import httpx

from roundtable.core.chat import ChatMember
from roundtable.core.providers.secrets import KeyRing
from roundtable.core.wechat.ilink import ClawBot
from roundtable.core.wechat.relay import Relay, Route
from roundtable.core.wechat.transport import Inbound, TransportError
from roundtable.core.wechat.wecom import WeComApp, key_names

log = logging.getLogger(__name__)

PAUSED_KEY = "wechat:paused"
CALLBACK_WARN = 3  # 回调连续验不过几次就提醒

# transport 名 → 实现。别处不按名字写分支：看接法有没有 parse（被动收）/ poll（主动拉）
TRANSPORTS: dict[str, type[Any]] = {"wecom_app": WeComApp, "clawbot": ClawBot}


class WeChatBridge:
    def __init__(
        self,
        rt: Any,
        keys: KeyRing,
        members: Callable[[], Sequence[ChatMember]],
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.rules = rt.config.roundtable.wechat
        self.app = TRANSPORTS[self.rules.transport](
            self.rules,
            keys,
            transport=transport,
            clock=clock,
            state_file=getattr(rt, "wechat_state", None),
        )
        self.relay = Relay(rt.repo, self.rules, members, rt.budget.now)
        self.members = members
        self.now: Callable[[], datetime] = rt.budget.now
        self.repo = rt.repo
        self.last_error: str | None = None
        self.last_sent: str | None = None
        self.callback_failures = 0  # 回调连续验不过的次数（重启清零）
        self.last_received: str | None = None

    @staticmethod
    def env_names(rules: Any) -> list[str]:
        return key_names(rules)

    @property
    def enabled(self) -> bool:
        return bool(self.rules.enabled)

    @property
    def paused(self) -> bool:
        return self.repo.setting(PAUSED_KEY) == "1"

    def set_paused(self, paused: bool) -> None:
        self.repo.set_setting(PAUSED_KEY, "1" if paused else "0")

    def state(self) -> str:
        """off 没开 / setup 缺设置 / paused 暂停 / error 出错 / ok 正常。"""
        if not self.enabled:
            return "off"
        if self.app.needs():
            return "setup"
        if self.paused:
            return "paused"
        if self.last_error or self.callback_failures >= CALLBACK_WARN:
            return "error"
        return "ok"

    def status(self) -> dict[str, Any]:
        """给网页 / 命令行看：开没开、缺哪些 .env 变量（只有名字）、最近一次出错。"""
        names = {m.id: m.name for m in self.members()}
        last = self.relay.last_member()
        return {
            "enabled": self.enabled,
            "state": self.state(),
            "paused": self.paused,
            "preview": self.rules.preview,
            "callback_failures": self.callback_failures,
            "callback_warn": self.callback_failures >= CALLBACK_WARN,
            "last_received": self.last_received,
            "transport": self.rules.transport,
            "can_send": self.app.can_send(),
            "can_receive": self.app.can_receive(),
            "needs": self.app.needs(),  # 还缺什么（.env 变量名、设置项、扫码登录……只有名字）
            "missing_env": self.app.missing(),
            "pulls": self.pulls,
            "last_member": names.get(last, last) if last else None,
            "last_sent": self.last_sent,
            "last_error": self.last_error,
        }

    # ---------- 推 ----------

    async def tick(self) -> int:
        """推一轮，返回推出去的条数。一条发不出去就停在它这里，下次再试（连续失败几次跳过）。"""
        if not self.enabled or self.paused or not self.app.can_send():
            return 0
        sent = 0
        for item in self.relay.pending():
            try:
                for part in item.parts:
                    await self.app.send_text(part)
            except TransportError as exc:
                self.last_error = str(exc)
                log.warning("微信通道：发不出去（%s）", exc)
                if not self.relay.failed(item):
                    self.relay.hold(item)
                break
            self.relay.done(item)
            self.last_sent = self.now().isoformat(timespec="seconds")
            self.last_error = None
            sent += 1
        return sent

    def interval(self) -> float:
        """隔多久看一次有没有要推的：你刚在微信里说过话时看得勤（成员一回就推），平时慢。"""
        if self.last_received:
            quiet = self.now() - datetime.fromisoformat(self.last_received)
            if quiet <= timedelta(minutes=self.rules.hot_minutes):
                return self.rules.hot_seconds
        return self.rules.poll_seconds

    async def say(self, text: str) -> None:
        """直接回你一句（帮助、提示）。发不出去只记下错误。"""
        try:
            await self.app.send_text(text)
        except TransportError as exc:
            self.last_error = str(exc)

    # ---------- 收 ----------

    @property
    def pulls(self) -> bool:
        """这种接法是不是后台主动去拉消息（官方 ClawBot）。"""
        return hasattr(self.app, "poll")

    def _callback(self) -> Any:
        if not self.enabled:
            raise TransportError("微信通道没开")
        if not hasattr(self.app, "parse"):
            raise TransportError("这种接法不用回调")
        return self.app

    def verify(self, params: Mapping[str, str]) -> str:
        app = self._callback()
        try:
            plain = app.verify_url(
                params.get("msg_signature", ""),
                params.get("timestamp", ""),
                params.get("nonce", ""),
                params.get("echostr", ""),
            )
        except TransportError:
            self.callback_failures += 1
            raise
        self.callback_failures = 0
        return plain

    def receive(self, params: Mapping[str, str], body: bytes) -> Route | None:
        """解开一条回调。不是你发的、重发的、不是文字的 → 不交给成员（后者回一句提示）。"""
        app = self._callback()
        try:
            msg: Inbound = app.parse(
                params.get("msg_signature", ""),
                params.get("timestamp", ""),
                params.get("nonce", ""),
                body,
            )
        except TransportError:
            self.callback_failures += 1
            raise
        self.callback_failures = 0
        return self._accept(msg)

    async def pull(self) -> list[Route]:
        """主动拉一次（长轮询，官方 ClawBot）。还不能拉时抛 NotReady，出错抛 TransportError。"""
        if not self.enabled or not self.pulls:
            return []
        msgs: list[Inbound] = await self.app.poll()
        routes = [self._accept(m) for m in msgs]
        return [r for r in routes if r is not None]

    def _accept(self, msg: Inbound) -> Route | None:
        """一条收到的消息 → 交给谁。不是你发的、暂停中、重复的 → 不交；不是文字的回一句提示。"""
        if not self.app.is_owner(msg.user):
            return None  # 只认你自己
        if self.paused:
            return None
        self.last_received = self.now().isoformat(timespec="seconds")
        if msg.kind == "event":
            return None  # 进入应用、关注之类的事件
        if self.relay.seen(msg.msg_id):
            return None
        if msg.kind != "text":
            return Route(None, "", self.rules.not_text_text)
        return self.relay.route(msg.text)

    async def aclose(self) -> None:
        await self.app.aclose()
