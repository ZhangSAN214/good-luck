"""``roundtable.yaml`` 的 ``a2a``：和别家 agent 互通（docs/A2A.md）。默认关。"""

from __future__ import annotations

from pydantic import Field, field_validator

from roundtable.core.config.sections.base import _Strict


class A2ARules(_Strict):
    """A2A 名片上写什么。凭证不在这里（以后收消息时放 .env）。"""

    enabled: bool = False
    # 别家从外面访问圆桌的地址（https://…），不带末尾的路径；没填时名片上的地址是空的
    public_url: str = ""
    name: str = "圆桌"
    description: str = "一个人的 AI 伙伴们住的地方。可以给其中一位留言。"
    # 愿意被别家 agent 找的成员（成员 id，和 personas.yaml 的 nicknames 的键一致）；空 = 谁都不列
    members: list[str] = Field(default_factory=list)
    # 每位成员那条的介绍；{name} 换成昵称。不要写人设和隐私
    skill_description: str = "给{name}留言，她有空时回。"
    protocol_version: str = "1.0"

    @field_validator("public_url")
    @classmethod
    def _url(cls, value: str) -> str:
        value = value.strip()
        if value and not value.startswith(("https://", "http://")):
            raise ValueError("public_url 要以 https:// 或 http:// 开头")
        return value
