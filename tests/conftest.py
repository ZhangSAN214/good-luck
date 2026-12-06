"""全部测试共用：不联网。"""

from __future__ import annotations

import os
import time
from datetime import UTC

import pytest

import roundtable.core.browse as browse
import roundtable.core.stickers.emoji as emoji_images
from roundtable.core.config.loader import NO_LOCAL_ENV

# 本机的 config/*.local.yaml 不影响测试。导入时就设：子目录的 conftest 会在
# pytest_configure 之前导入，并在模块级读配置。
os.environ[NO_LOCAL_ENV] = "1"

# 测试一律按 UTC 过日子：不少用例拿固定的 UTC 钟点去对「几点发朋友圈、谁在睡觉」，
# 主时区默认跟随本机，电脑不在 UTC（夏令时的英国、国内）时会算到别的钟点上去。
# 导入时就设，xdist 的每个工作进程、端到端测试起的服务和浏览器都跟着是 UTC。
os.environ["TZ"] = "UTC"
_HAS_TZSET = hasattr(time, "tzset")
if _HAS_TZSET:
    time.tzset()


@pytest.fixture(autouse=True)
def _utc_home_zone(request, monkeypatch):
    """Windows 没有 ``time.tzset``，进程里的本机时区改不了：把「跟随本机」的主时区当成 UTC。
    测主时区本身的用例（tests/core/test_hometz.py）不动。"""
    if _HAS_TZSET or request.module.__name__.endswith("test_hometz"):
        return
    from roundtable.core.hometz import HomeZone

    monkeypatch.setattr(HomeZone, "local", lambda self, moment: moment.astimezone(self.tz() or UTC))


@pytest.fixture(autouse=True)
def _no_feed_network(monkeypatch):
    """成员上网的订阅源抓取一律失败（需要内容的测试自己注入 fetch）。"""

    async def offline(url, timeout_s, max_bytes):
        raise browse.FeedError("测试不联网")

    monkeypatch.setattr(browse, "http_fetch", offline)


@pytest.fixture(autouse=True)
def _no_emoji_network(monkeypatch):
    """emoji 图一律下载不到（网页退回系统字体）；要测下载的测试自己注入 fetch。"""
    monkeypatch.setattr(emoji_images, "_http_fetch", lambda url: None)


@pytest.fixture(autouse=True)
def _members_awake(request, monkeypatch):
    """测试用的是真实钟点：成员一律当醒着，免得半夜跑测试时消息被「睡着没看到」。
    要测作息的测试请求 ``real_rhythm`` 夹具。"""
    if "real_rhythm" in request.fixturenames:
        return
    from roundtable.core.member.rhythm import Rhythm

    monkeypatch.setattr(Rhythm, "asleep", lambda self, member, at: False)


@pytest.fixture
def real_rhythm():
    """照真实作息判断成员睡没睡（配合固定的 budget.now 用）。"""


@pytest.fixture(autouse=True)
def _pace_instant(request, monkeypatch):
    """回话节拍（等你说完、忙时晚回、按字数停顿）会真的等：测试里一律不等，
    气泡间隔用原来的固定值。要测节拍的测试请求 ``real_pace`` 夹具。"""
    if "real_pace" in request.fixturenames:
        return
    from roundtable.core.member.pace import Pace

    monkeypatch.setattr(Pace, "debounce", lambda self, room, at: 0.0)
    monkeypatch.setattr(Pace, "busy_delay", lambda self, member, room, text, at: 0.0)
    monkeypatch.setattr(Pace, "gap", lambda self, member, text, base: base)


@pytest.fixture(autouse=True)
def _known_user(request, monkeypatch):
    """「第一次见你」看和你来回了几次；测试里一般没有关系记录，一律当聊过很多。
    要测初见的测试请求 ``first_meeting`` 夹具。"""
    if "first_meeting" in request.fixturenames:
        return
    from roundtable.core.member.brain import Brain

    monkeypatch.setattr(Brain, "_exchanges", lambda self, member: 10**6)


@pytest.fixture(autouse=True)
def _no_life_phase(request, monkeypatch):
    """生活阶段（忙季、小感冒……）每天按随机数排：测试里一律不排，免得精力、念头被随机挪动。
    要测阶段的测试请求 ``life_phase`` 夹具。"""
    if "life_phase" in request.fixturenames:
        return
    from roundtable.core.member.phase import Phase

    monkeypatch.setattr(Phase, "_roll", lambda self, member, data, at: None)


@pytest.fixture
def life_phase():
    """按真实规则排生活阶段。"""


@pytest.fixture
def first_meeting():
    """按真实的来回次数判断第一次见你。"""


@pytest.fixture
def real_pace():
    """照真实规则算回话节拍（配合注入的 sleep 和固定的 budget.now 用）。"""
