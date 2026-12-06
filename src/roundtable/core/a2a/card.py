"""A2A 名片（Agent Card，docs/A2A.md）：告诉别家 agent「这里有谁、怎么联系」的一份 JSON。

按 A2A 1.0 的写法：``supportedInterfaces`` 里写地址、绑定方式和协议版本；每位愿意被找的成员是一条
``skills``。只放昵称和你在配置里写的一句介绍，**不放人设、记忆、模型和渠道**。

纯函数：不读库、不联网、不调模型。名片现在只能用命令行打印出来看（``roundtable a2a-card``），
还没有对外的网址；收消息是下一步（见文档的「下一步」）。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from roundtable.core.config.sections.a2a import A2ARules

WELL_KNOWN = "/.well-known/agent-card.json"  # A2A 约定的名片路径（以后对外时用）
ENDPOINT = "/a2a"  # 以后收消息的路径
BINDING = "JSONRPC"
SCHEME = "bearer"
TEXT = "text/plain"


def listed(rules: A2ARules, nicknames: Mapping[str, str]) -> list[tuple[str, str]]:
    """名片上列出的成员：（成员 id，昵称）。只列配置里点了名、而且有昵称的，按配置的顺序。"""
    seen: list[tuple[str, str]] = []
    for member in rules.members:
        name = nicknames.get(member)
        if name and (member, name) not in seen:
            seen.append((member, name))
    return seen


def build_card(rules: A2ARules, nicknames: Mapping[str, str], version: str) -> dict[str, Any]:
    """生成名片。``rules.public_url`` 没填时地址留空（名片不完整，别家连不上）。"""
    base = rules.public_url.rstrip("/")
    skills = [
        {
            "id": f"chat-{index}",
            "name": name,
            "description": rules.skill_description.replace("{name}", name),
            "tags": ["chat"],
        }
        for index, (_member, name) in enumerate(listed(rules, nicknames), start=1)
    ]
    return {
        "name": rules.name,
        "description": rules.description,
        "version": version,
        "supportedInterfaces": [
            {
                "url": f"{base}{ENDPOINT}" if base else "",
                "protocolBinding": BINDING,
                "protocolVersion": rules.protocol_version,
            }
        ],
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": [TEXT],
        "defaultOutputModes": [TEXT],
        "securitySchemes": {SCHEME: {"httpAuthSecurityScheme": {"scheme": "Bearer"}}},
        "securityRequirements": [{"schemes": {SCHEME: {"list": []}}}],
        "skills": skills,
    }


def problems(rules: A2ARules, nicknames: Mapping[str, str]) -> list[str]:
    """名片还差什么（给命令行和以后的自检用）。"""
    found: list[str] = []
    if not rules.enabled:
        found.append("互通没打开（a2a.enabled）")
    if not rules.public_url:
        found.append("没填对外地址（a2a.public_url）")
    if not listed(rules, nicknames):
        found.append("没有点名愿意被找的成员（a2a.members）")
    unknown = [m for m in rules.members if m not in nicknames]
    if unknown:
        found.append("不认识的成员：" + "、".join(unknown))
    return found
