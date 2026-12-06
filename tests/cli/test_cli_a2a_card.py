"""roundtable a2a-card：只打印名片，不联网。"""

from __future__ import annotations

import argparse
import io
import json

from roundtable.cli import cmd_a2a_card


def test_prints_card_and_what_is_missing():
    out = io.StringIO()
    assert cmd_a2a_card(argparse.Namespace(), out) == 0
    text = out.getvalue()
    card = json.loads(text[: text.index("\n# ")])
    assert card["skills"] == [] and "supportedInterfaces" in card
    assert text.count("# 还差：") == 3
