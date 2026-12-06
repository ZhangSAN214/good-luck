"""A2A 名片：纯函数，不联网。"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from roundtable.core.a2a import WELL_KNOWN, build_card
from roundtable.core.a2a.card import listed, problems
from roundtable.core.config import load_config
from roundtable.core.config.sections.a2a import A2ARules

NAMES = {"va": "甲", "vb": "乙"}


def test_default_is_off_and_lists_nobody():
    rules = load_config().roundtable.a2a
    assert rules.enabled is False and rules.members == [] and rules.public_url == ""
    card = build_card(rules, NAMES, "1.2.3")
    assert card["skills"] == [] and card["supportedInterfaces"][0]["url"] == ""
    assert len(problems(rules, NAMES)) == 3


def test_card_shape_follows_a2a_v1():
    rules = A2ARules(enabled=True, public_url="https://rt.example.test/", members=["vb", "va"])
    card = build_card(rules, NAMES, "1.2.3")
    assert WELL_KNOWN == "/.well-known/agent-card.json"
    assert card["version"] == "1.2.3" and card["name"] and card["description"]
    assert card["supportedInterfaces"] == [
        {
            "url": "https://rt.example.test/a2a",
            "protocolBinding": "JSONRPC",
            "protocolVersion": "1.0",
        }
    ]
    assert card["capabilities"] == {"streaming": False, "pushNotifications": False}
    assert card["defaultInputModes"] == card["defaultOutputModes"] == ["text/plain"]
    assert "bearer" in card["securitySchemes"] and card["securityRequirements"]
    assert [s["name"] for s in card["skills"]] == ["乙", "甲"]  # 按配置的顺序
    assert card["skills"][0]["description"] == "给乙留言，她有空时回。"
    assert problems(rules, NAMES) == []
    json.dumps(card)  # 能序列化


def test_card_never_carries_member_ids_models_or_persona():
    rules = A2ARules(enabled=True, public_url="https://x.test", members=["va"])
    text = json.dumps(build_card(rules, {"va": "甲"}, "1"), ensure_ascii=False)
    assert "va" not in text.replace("x.test/a2a", "")  # 成员 id（厂商）不出现，只有昵称


def test_unknown_and_duplicate_members():
    rules = A2ARules(members=["va", "nope", "va"])
    assert listed(rules, NAMES) == [("va", "甲")]
    assert any("nope" in p for p in problems(rules, NAMES))


def test_config_is_strict():
    with pytest.raises(ValidationError):
        A2ARules(public_url="ftp://x")
    with pytest.raises(ValidationError):
        A2ARules(token="secret")
