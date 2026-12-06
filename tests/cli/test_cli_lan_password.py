"""roundtable lan-password：在跑圆桌的机器上设访问口令（隐藏输入、两遍确认、只发给本机）。"""

from __future__ import annotations

import argparse
import io

from roundtable.cli import build_parser, cmd_lan_password

PW = "Morning" + "2026"


def _args(*argv) -> argparse.Namespace:
    return build_parser().parse_args(["lan-password", *argv])


def _asker(*answers):
    it = iter(answers)
    return lambda prompt: next(it)


def test_sets_password_on_local_server():
    seen = {}

    def post(url, body):
        seen.update(url=url, body=body)
        return 200, {"ok": True}

    out = io.StringIO()
    assert cmd_lan_password(_args("--port", "8123"), out, ask=_asker(PW, PW), post=post) == 0
    assert seen == {"url": "http://127.0.0.1:8123/api/lan/password", "body": {"password": PW}}
    assert "设好了" in out.getvalue() and PW not in out.getvalue()  # 口令不打印


def test_mismatch_or_bad_length_changes_nothing():
    def post(url, body):  # pragma: no cover - 不该被调用
        raise AssertionError("不该发")

    out = io.StringIO()
    assert cmd_lan_password(_args(), out, ask=_asker(PW, PW + "x"), post=post) == 2
    assert "两次不一样" in out.getvalue()
    out = io.StringIO()
    assert cmd_lan_password(_args(), out, ask=_asker("abc"), post=post) == 2
    assert "长度" in out.getvalue()


def test_server_not_running_or_refused():
    def down(url, body):
        raise ConnectionRefusedError

    out = io.StringIO()
    assert cmd_lan_password(_args(), out, ask=_asker(PW, PW), post=down) == 1
    assert "连不上" in out.getvalue()

    out = io.StringIO()
    refused = lambda url, body: (403, {"detail": "只能在本机设置"})  # noqa: E731
    assert cmd_lan_password(_args(), out, ask=_asker(PW, PW), post=refused) == 1
    assert "只能在本机设置" in out.getvalue()
