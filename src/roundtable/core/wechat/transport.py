"""微信通道的接法（transport）共用的东西（docs/WECHAT.md）。

一种接法要会：
- ``needs()``：还缺什么才能用（.env 变量名、设置项、「扫码登录」……只有名字，给网页和 doctor 看）
- ``can_send()`` / ``can_receive()``、``send_text(text)``、``is_owner(user)``（只认你本人）
- 被动收（企业微信回调）：``verify_url`` / ``parse``；主动拉（官方 ClawBot 长轮询）：``poll()``

接法在 ``bridge.TRANSPORTS`` 登记，别处不按名字写分支：看有没有 ``poll`` / ``parse`` 方法。
"""

from __future__ import annotations

from dataclasses import dataclass


class TransportError(RuntimeError):
    """发不出去、收不到、验不过。文字已脱敏，不含 key。"""


class NotReady(TransportError):
    """还不能拉消息（没登录、登录过期）：后台过一会儿再看，不算出错。"""


@dataclass(frozen=True)
class Inbound:
    """收到的一条：kind 是 text / image / voice / file / video / event …。"""

    user: str
    kind: str
    text: str
    msg_id: str
