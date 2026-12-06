"""微信官方 ClawBot 扫码登录：状态机（等扫码、已扫、验证码、换节点、过期换码、成功）。不联网。"""

from __future__ import annotations

import json

import httpx
import pytest

from roundtable.core.config.sections.chat import WeChatRules
from roundtable.core.wechat.ilink import IlinkApi, IlinkStore
from roundtable.core.wechat.login import LoginFailed, login

from .test_ilink import BASE, BOT, ME, TOKEN

RULES = WeChatRules(enabled=True, transport="clawbot", timeout_s=1)
ENTRY = "ilinkai.weixin.qq.com"
OK = {
    "status": "confirmed",
    "bot_token": TOKEN,
    "ilink_bot_id": BOT,
    "ilink_user_id": ME,
    "baseurl": BASE,
}


class FakeLogin:
    def __init__(self, statuses: list[dict]) -> None:
        self.statuses = list(statuses)
        self.calls: list[httpx.Request] = []
        self.qr = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if request.url.path.endswith("/get_bot_qrcode"):
            self.qr += 1
            data = {
                "qrcode": f"qr-{self.qr}",
                "qrcode_img_content": f"https://w.qq.com/q/{self.qr}",
            }
            return httpx.Response(200, json=data)
        if request.url.path.endswith("/get_qrcode_status"):
            step = self.statuses.pop(0) if self.statuses else {"status": "wait"}
            if step.get("timeout"):
                raise httpx.ReadTimeout("hold", request=request)
            return httpx.Response(200, json=step)
        return httpx.Response(404)

    def status_calls(self) -> list[httpx.Request]:
        return [r for r in self.calls if r.url.path.endswith("/get_qrcode_status")]


async def nosleep(seconds: float) -> None:
    return None


async def run(fake, tmp_path, **kw):
    api = IlinkApi(RULES, transport=httpx.MockTransport(fake.handler))
    store = IlinkStore(tmp_path / "wechat_ilink.json")
    shown, said = [], []
    try:
        info = await login(api, store, show=shown.append, say=said.append, sleep=nosleep, **kw)
    finally:
        await api.aclose()
    return info, store, shown, said


async def test_scan_confirm_saves_login(tmp_path):
    fake = FakeLogin([{"status": "wait"}, {"timeout": True}, {"status": "scaned"}, OK])
    info, store, shown, said = await run(fake, tmp_path)
    assert info["ilink_user_id"] == ME and shown == ["https://w.qq.com/q/1"]
    assert said == ["扫到了，请在手机上点确认。"]
    assert store.load() == {
        "bot_token": TOKEN,
        "baseurl": BASE,
        "ilink_bot_id": BOT,
        "ilink_user_id": ME,
    }
    qr = next(r for r in fake.calls if r.url.path.endswith("/get_bot_qrcode"))
    assert qr.method == "POST" and qr.url.params["bot_type"] == "3"
    assert json.loads(qr.content)["local_token_list"] == []
    assert "Authorization" not in qr.headers  # 登录前没有 token
    first = fake.status_calls()[0]
    assert first.url.host == ENTRY and first.url.params["qrcode"] == "qr-1"
    assert first.headers["iLink-App-ClientVersion"] == "132102"


async def test_expired_qr_is_refreshed_then_gives_up(tmp_path):
    fake = FakeLogin([{"status": "expired"}, OK])
    info, _, shown, said = await run(fake, tmp_path)
    assert shown == ["https://w.qq.com/q/1", "https://w.qq.com/q/2"] and "过期" in said[0]
    assert fake.status_calls()[-1].url.params["qrcode"] == "qr-2"
    fake = FakeLogin([{"status": "expired"}] * 5)
    with pytest.raises(LoginFailed, match="过期太多次"):
        await run(fake, tmp_path)


async def test_verify_code_and_redirect(tmp_path):
    fake = FakeLogin(
        [
            {"status": "need_verifycode"},
            {"status": "scaned_but_redirect", "redirect_host": "node9.weixin.qq.com"},
            OK,
        ]
    )
    info, *_ = await run(fake, tmp_path, ask_code=lambda: " 4821 ")
    calls = fake.status_calls()
    assert calls[1].url.params["verify_code"] == "4821"
    assert calls[2].url.host == "node9.weixin.qq.com"
    assert info["bot_token"] == TOKEN


async def test_redirect_to_foreign_host_is_refused(tmp_path):
    for bad in ("evil.example.com", "weixin.qq.com.evil.com", "a/b.weixin.qq.com", ""):
        fake = FakeLogin([{"status": "scaned_but_redirect", "redirect_host": bad}])
        with pytest.raises(LoginFailed, match="节点地址"):
            await run(fake, tmp_path)


async def test_gives_up_after_deadline_or_missing_fields(tmp_path):
    ticks = iter(range(0, 10_000, 100))
    fake = FakeLogin([])
    with pytest.raises(LoginFailed, match="等太久"):
        await run(fake, tmp_path, wait_s=250, clock=lambda: next(ticks))
    fake = FakeLogin([{"status": "confirmed", "bot_token": ""}])
    with pytest.raises(LoginFailed, match="没给登录信息"):
        await run(fake, tmp_path)
    assert IlinkStore(tmp_path / "wechat_ilink.json").load() == {}
