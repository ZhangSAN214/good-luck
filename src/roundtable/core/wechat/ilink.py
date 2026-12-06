"""微信官方 ClawBot（transport ``clawbot``，docs/WECHAT.md）：腾讯的 iLink Bot 接口。
个人微信里一对一的聊天窗口，不用企业微信、不用公网回调（服务器自己去拉）。

接口（社区整理的协议，官方 openclaw-weixin 插件同款；版本号在配置里，变了改配置）：
- 登录：``get_bot_qrcode`` 拿二维码 → 你用微信扫码确认 → ``get_qrcode_status`` 给 ``bot_token``、
  ``baseurl``、``ilink_user_id``（你）。由 ``roundtable wechat-login`` 做，服务不经手扫码。
- 收：``POST getupdates`` 长轮询（服务器最多挂 35 秒），带游标 ``get_updates_buf``。
- 发：``POST sendmessage``，**必须带 context_token**（你发来的每条消息都带一个）。所以要你先在微信里
  发过一句；之后成员主动找你用最近一次的 token（腾讯没写它多久过期，发不出去时提示你再说一句）。
- ``ret`` / ``errcode`` 为 -14：登录过期，停下来等重新扫码。

登录状态（token、游标、context_token）存在 ``data/wechat_ilink.json``（权限 600，不进数据库、不进
搬家包）；token 在内存里包成 ``Secret``，只有这个文件取原值，日志和报错里不出现。只认扫码的那个人。
"""

from __future__ import annotations

import base64
import contextlib
import json
import os
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from roundtable.core.config.sections.chat import WeChatRules
from roundtable.core.providers.secrets import KeyRing, Secret, redact
from roundtable.core.wechat.transport import Inbound, NotReady, TransportError

STATE_FILE = "wechat_ilink.json"
EXPIRED = -14  # 登录过期
ITEM_KINDS = {1: "text", 2: "image", 3: "voice", 4: "file", 5: "video"}
USER_MESSAGE = 1  # message_type：1 你发的，2 bot 发的
BOT_MESSAGE = 2
FINISHED = 2  # message_state
LOGIN_FIELDS = ("bot_token", "baseurl", "ilink_bot_id", "ilink_user_id")
LOGIN_HINT = "扫码登录（roundtable wechat-login）"
FIRST_HINT = "先在微信里给 ClawBot 发一句话"


class IlinkError(TransportError):
    """iLink 接口出错。文字已脱敏。"""


class IlinkStore:
    """``data/wechat_ilink.json``：登录信息 + 游标 + context_token。

    登录命令和服务是两个进程：服务只改游标、context_token 和过期标记，改之前先读盘，
    登录信息永远以盘上的为准（不会把刚扫码的新登录冲掉）。
    """

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._memory: dict[str, Any] = {}  # 没有文件时（测试、内存库）只放内存

    def load(self) -> dict[str, Any]:
        if self.path is None:
            return dict(self._memory)
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, data: dict[str, Any]) -> None:
        if self.path is None:
            self._memory = dict(data)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with contextlib.suppress(OSError):  # Windows 上没有这种权限位
            os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def save_login(self, login: dict[str, str]) -> None:
        """扫码成功：换登录信息，旧的游标和 context_token 一起清掉（不能带到新登录里）。"""
        self._write({k: str(login.get(k) or "") for k in LOGIN_FIELDS})

    def update(self, **fields: Any) -> dict[str, Any]:
        data = self.load()
        data.update(fields)
        self._write(data)
        return data

    def clear(self) -> None:
        if self.path is None:
            self._memory = {}
            return
        with contextlib.suppress(OSError):
            self.path.unlink()


def _uin() -> str:
    """X-WECHAT-UIN：每次请求一个随机 uint32，写成十进制再 base64。"""
    return base64.b64encode(str(secrets.randbits(32)).encode()).decode()


class IlinkApi:
    """iLink 的 HTTP 调用（登录命令和服务共用）。不重试；token 只在组装请求头时取原值。"""

    def __init__(
        self,
        rules: WeChatRules,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.rules = rules
        self._client = httpx.AsyncClient(transport=transport)

    def _base_info(self) -> dict[str, str]:
        return {"channel_version": self.rules.ilink_channel_version, "bot_agent": "roundtable/1.0"}

    def _headers(self, token: Secret | None) -> dict[str, str]:
        head = {
            "Content-Type": "application/json",
            "AuthorizationType": "ilink_bot_token",
            "X-WECHAT-UIN": _uin(),
            "iLink-App-Id": "bot",
            "iLink-App-ClientVersion": str(self.rules.ilink_client_version),
        }
        if token is not None:
            head["Authorization"] = f"Bearer {token.reveal()}"
        return head

    async def post(
        self,
        base: str,
        path: str,
        body: dict[str, Any],
        token: Secret | None,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """POST 一个业务接口。超时抛 TimeoutError（长轮询超时是正常的，由调用方决定怎么算）。"""
        hide = [token.reveal()] if token is not None else []
        try:
            resp = await self._client.post(
                f"{base.rstrip('/')}/ilink/bot/{path}",
                json={**body, "base_info": self._base_info()},
                headers=self._headers(token),
                timeout=timeout or self.rules.timeout_s,
            )
        except httpx.TimeoutException:
            raise TimeoutError from None
        except httpx.HTTPError as exc:
            raise IlinkError(f"连不上微信 iLink：{type(exc).__name__}") from None
        return _decode(resp, hide)

    async def get(
        self, base: str, path: str, params: dict[str, str], *, timeout: float | None = None
    ) -> dict[str, Any]:
        head = {
            "iLink-App-Id": "bot",
            "iLink-App-ClientVersion": str(self.rules.ilink_client_version),
        }
        try:
            resp = await self._client.get(
                f"{base.rstrip('/')}/ilink/bot/{path}",
                params=params,
                headers=head,
                timeout=timeout or self.rules.timeout_s,
            )
        except httpx.TimeoutException:
            raise TimeoutError from None
        except httpx.HTTPError as exc:
            raise IlinkError(f"连不上微信 iLink：{type(exc).__name__}") from None
        return _decode(resp, [])

    async def aclose(self) -> None:
        await self._client.aclose()


def _decode(resp: httpx.Response, hide: list[str]) -> dict[str, Any]:
    if resp.status_code != 200:
        raise IlinkError(f"微信 iLink 返回 HTTP {resp.status_code}")
    try:
        data = resp.json()
    except ValueError:
        raise IlinkError("微信 iLink 返回的不是 JSON") from None
    if not isinstance(data, dict):
        raise IlinkError("微信 iLink 返回的格式不对")
    code = int(data.get("ret") or 0) or int(data.get("errcode") or 0)
    if code:
        msg = redact(str(data.get("errmsg") or ""), hide)[:200]
        err = IlinkError(f"微信 iLink 错误 {code}：{msg}".rstrip("："))
        err.code = code  # type: ignore[attr-defined]
        raise err
    return data


def message_text(msg: dict[str, Any]) -> tuple[str, str]:
    """一条消息 → (kind, 文字)。全是文字就是 text；带别的东西按第一样算。"""
    items = [i for i in msg.get("item_list") or [] if isinstance(i, dict)]
    kinds = [ITEM_KINDS.get(int(i.get("type") or 0), "unknown") for i in items]
    text = "".join(
        str((i.get("text_item") or {}).get("text") or "")
        for i in items
        if int(i.get("type") or 0) == 1
    )
    other = next((k for k in kinds if k != "text"), None)
    if other is not None and not text.strip():
        return other, ""
    return ("text" if text.strip() else (other or "unknown")), text


class ClawBot:
    """官方 ClawBot 接法：长轮询收、带 context_token 发。"""

    def __init__(
        self,
        rules: WeChatRules,
        keys: KeyRing,  # 不用 .env 里的 key：登录靠扫码
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
        state_file: Path | None = None,
    ) -> None:
        self.rules = rules
        self.api = IlinkApi(rules, transport=transport)
        self.store = IlinkStore(state_file)
        self._clock = clock
        self._state: dict[str, Any] = {}
        self._token: Secret | None = None
        self._started = False  # 这次登录发过 notifystart 没有
        self._reload()

    # ---------- 状态 ----------

    def _reload(self) -> None:
        """读盘：登录信息以盘上的为准（登录命令在另一个进程里写）。"""
        self._adopt(self.store.load())

    def _adopt(self, data: dict[str, Any]) -> None:
        """盘上的状态放进内存：token 只留在 Secret 里，内存里的字典不带原值。"""
        raw = str(data.pop("bot_token", "") or "")
        self._state = data
        if raw and (self._token is None or self._token.reveal() != raw):
            self._token = Secret(raw)
            self._started = False
        elif not raw:
            self._token = None

    def _logged_in(self) -> bool:
        return self._token is not None and not self._state.get("expired")

    def _base(self) -> str:
        return str(self._state.get("baseurl") or self.rules.ilink_base)

    def missing(self) -> list[str]:
        return []  # 不用 .env 变量

    def needs(self) -> list[str]:
        self._reload()
        if self._token is None:
            return [LOGIN_HINT]
        if self._state.get("expired"):
            return [f"登录过期了，重新{LOGIN_HINT}"]
        if not self._state.get("context_token"):
            return [FIRST_HINT]
        return []

    def can_receive(self) -> bool:
        return self._logged_in()

    def can_send(self) -> bool:
        return self._logged_in() and bool(self._state.get("context_token"))

    def is_owner(self, user: str) -> bool:
        owner = str(self._state.get("ilink_user_id") or "")
        return bool(owner) and user == owner

    # ---------- 发 ----------

    async def send_text(self, text: str) -> None:
        self._reload()
        if not self._logged_in() or self._token is None:
            raise IlinkError(f"还不能发：{LOGIN_HINT}")
        context = str(self._state.get("context_token") or "")
        owner = str(self._state.get("ilink_user_id") or "")
        if not context or not owner:
            raise IlinkError(f"还不能发：{FIRST_HINT}")
        body = {
            "msg": {
                "from_user_id": "",
                "to_user_id": owner,
                "client_id": f"openclaw-weixin-{secrets.token_hex(8)}",
                "message_type": BOT_MESSAGE,
                "message_state": FINISHED,
                "context_token": context,
                "item_list": [{"type": 1, "text_item": {"text": text}}],
            }
        }
        try:
            await self.api.post(self._base(), "sendmessage", body, self._token)
        except TimeoutError:
            raise IlinkError("发消息超时") from None
        except IlinkError as exc:
            self._maybe_expired(exc)
            raise

    def _maybe_expired(self, exc: IlinkError) -> None:
        if getattr(exc, "code", None) == EXPIRED:
            self._adopt(self.store.update(expired=True))

    # ---------- 收 ----------

    async def poll(self) -> list[Inbound]:
        """长轮询一次。没登录 / 登录过期抛 NotReady（后台过一会儿再看）；超时是空结果。"""
        self._reload()
        if not self._logged_in() or self._token is None:
            raise NotReady(LOGIN_HINT)
        token = self._token
        if not self._started:
            self._started = True
            with contextlib.suppress(TransportError, TimeoutError):  # 尽力而为，失败不影响收发
                await self.api.post(self._base(), "msg/notifystart", {}, token)
        cursor = str(self._state.get("get_updates_buf") or "")
        hold = float(self._state.get("hold_s") or self.rules.ilink_hold_s)
        try:
            data = await self.api.post(
                self._base(),
                "getupdates",
                {"get_updates_buf": cursor},
                token,
                timeout=hold + self.rules.timeout_s,
            )
        except TimeoutError:
            return []
        except IlinkError as exc:
            self._maybe_expired(exc)
            if getattr(exc, "code", None) == EXPIRED:
                raise NotReady("登录过期") from None
            raise
        changes: dict[str, Any] = {}
        if data.get("get_updates_buf"):
            changes["get_updates_buf"] = str(data["get_updates_buf"])
        if data.get("longpolling_timeout_ms"):
            changes["hold_s"] = min(120.0, max(5.0, float(data["longpolling_timeout_ms"]) / 1000))
        out: list[Inbound] = []
        for msg in data.get("msgs") or []:
            if not isinstance(msg, dict) or int(msg.get("message_type") or 0) != USER_MESSAGE:
                continue
            user = str(msg.get("from_user_id") or "")
            if self.is_owner(user) and msg.get("context_token"):
                changes["context_token"] = str(msg["context_token"])  # 只记你本人会话的
            kind, text = message_text(msg)
            ident = msg.get("message_id") or msg.get("client_id") or msg.get("seq") or ""
            out.append(Inbound(user=user, kind=kind, text=text, msg_id=str(ident)))
        if changes:
            self._adopt(self.store.update(**changes))
        return out

    async def aclose(self) -> None:
        await self.api.aclose()
