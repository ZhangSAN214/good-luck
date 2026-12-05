"""doctor 的微信通道检查（docs/WECHAT.md）：没开不报；缺设置、验不过、发不出去、暂停各有提示。"""

from __future__ import annotations

from roundtable.core.firstaid import check_wechat


def test_off_means_nothing():
    assert check_wechat(None) == [] and check_wechat({"enabled": False}) == []


def test_missing_settings_listed_by_name():
    (f,) = check_wechat(
        {"enabled": True, "missing_env": ["WECOM_APP_SECRET"], "agent_id_set": False}
    )
    assert f.level == "warn" and "WECOM_APP_SECRET" in f.detail and "wechat.agent_id" in f.detail


def test_callback_error_paused_and_ok():
    base = {"enabled": True, "missing_env": [], "agent_id_set": True, "to_user_set": True}
    (f,) = check_wechat({**base, "callback_warn": True, "callback_failures": 4})
    assert f.level == "warn" and "Token" in f.fix
    (f,) = check_wechat({**base, "last_error": "企业微信错误 60020：not allow"})
    assert f.level == "warn" and "可信 IP" in f.fix
    (f,) = check_wechat({**base, "paused": True})
    assert f.level == "info"
    (f,) = check_wechat(base)
    assert f.level == "ok"
