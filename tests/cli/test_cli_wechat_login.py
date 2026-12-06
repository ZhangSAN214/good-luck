"""roundtable wechat-login：终端里出二维码，扫码成功后把登录状态存在本机；--logout 删掉。"""

from __future__ import annotations

import argparse
import io
import json

import httpx

from roundtable.cli import build_parser, cmd_wechat_login

from ..core.wechat.test_ilink import TOKEN
from ..core.wechat.test_login import OK, FakeLogin, nosleep


def _args(*argv) -> argparse.Namespace:
    return build_parser().parse_args(["wechat-login", *argv])


async def test_login_shows_qr_and_saves_state(tmp_path):
    state = tmp_path / "wechat_ilink.json"
    fake = FakeLogin([{"status": "scaned"}, OK])
    out = io.StringIO()
    code = await cmd_wechat_login(
        _args(), out, transport=httpx.MockTransport(fake.handler), state_file=state, sleep=nosleep
    )
    text = out.getvalue()
    assert code == 0 and "登录好了" in text and "https://w.qq.com/q/1" in text
    assert "█" in text or "▀" in text or "▄" in text  # 终端二维码
    assert TOKEN not in text  # 登录信息不打印
    assert json.loads(state.read_text(encoding="utf-8"))["bot_token"] == TOKEN
    assert "wechat.transport: clawbot" in text  # 默认配置还没切到 clawbot：提醒一句


async def test_login_failure_and_logout(tmp_path):
    state = tmp_path / "wechat_ilink.json"
    fake = FakeLogin([{"status": "expired"}] * 5)
    out = io.StringIO()
    code = await cmd_wechat_login(
        _args(), out, transport=httpx.MockTransport(fake.handler), state_file=state, sleep=nosleep
    )
    assert code == 1 and "没登上" in out.getvalue() and not state.exists()
    state.write_text("{}", encoding="utf-8")
    out = io.StringIO()
    assert await cmd_wechat_login(_args("--logout"), out, state_file=state) == 0
    assert not state.exists() and "已退出" in out.getvalue()
