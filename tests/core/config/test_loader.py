"""配置加载与校验（阶段 1）。"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml

from roundtable.core.config import DEFAULT_CONFIG_DIR, ConfigError, load_config
from roundtable.core.config.loader import NO_LOCAL_ENV, deep_merge


@pytest.fixture
def config_dir(tmp_path: Path) -> Path:
    shutil.copytree(DEFAULT_CONFIG_DIR, tmp_path / "config")
    return tmp_path / "config"


def edit(config_dir: Path, filename: str, change: Callable[[dict], None]) -> None:
    path = config_dir / filename
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def expect_error(config_dir: Path, *fragments: str) -> str:
    with pytest.raises(ConfigError) as info:
        load_config(config_dir)
    message = str(info.value)
    for fragment in fragments:
        assert fragment in message, message
    return message


# --- 仓库自带的配置 -----------------------------------------------------------


def test_repo_config_loads_with_defaults():
    cfg = load_config()
    rt = cfg.roundtable
    assert rt.seats == 12 and rt.reviews_per_answer == 3
    assert (rt.budget.monthly_usd, rt.budget.daily_usd, rt.budget.warn_ratio) == (20.0, 3.0, 0.8)
    assert rt.channel_mode == "auto"
    assert rt.pipeline == ["answer", "review", "revise", "synthesize", "reveal"]
    assert set(rt.prompts) == {
        "sticker_draw",
        "sticker_check",
        "sticker_anim",
        "moment_photo",
        "moment_photo_brief",
        "moment_photo_tags",
        "planner",
        "panel",
        "ideate",
        "expand",
        "crossbreed",
        "vote",
        "organize",
        "answer",
        "review",
        "revise",
        "synthesize",
        "redo",
        "decompose",
        "volunteer",
        "assign",
        "discuss",
        "adjust",
        "clarify_offer",
        "clarify_answer",
        "clarify_reply",
        "work",
        "decompose_retry",
        "accept",
        "accept_fix",
        "style_extract",
        "office_intake",
        "office_handle",
        "office_check",
        "chat",
        "chat_dm",
        "chat_work",
        "memory_roll",
        "memory_profile",
        "memory_items",
        "memory_night",
        "memory_diary",
        "memory_diary_result",
        "life_chat",
        "life_share",
        "meme_radar",
        "moment_post",
        "checkin_card",
        "travel_journal",
        "bili_share",
        "moment_comment",
        "office_fix",
        "office_speak",
        "office_decide",
        "office_review",
        "office_revise",
        "style_merge",
        "user_notes",
        "style_guide",
        "work_analyze",
        "work_research",
        "work_write",
        "work_prompt",
        "work_generate",
        "work_code",
        "work_verify",
        "work_review",
        "work_factcheck",
        "work_assemble",
        "cross_review",
        "rework",
        "merge",
        "attachments",
        "describe_image",
        "describe_video",
        "transcribe",
        "tools",
        "image_gen",
        "web_search",
        "web_fetch",
        "media_brief",
        "media_review",
        "media_refine",
        "media_rewrite",
        "work_media",
        "rework_media",
        "evolve_review",
        "evolution_card",
        "evolution_check",
        "evolution_plugins",
        "mail_summary",
        "mail_translate",
        "mail_digest",
        "perceive_fast",
        "perceive_fine",
        "perceive_listen",
        "member_eval",
        "growth_reflect",
        "growth_review",
        "relation_insight",
        "plain_talk",
        "plain_rewrite",
        "arcade_holdem",
        "arcade_cards",
        "arcade_workshop_build",
        "arcade_workshop_review",
        "arcade_workshop_fix",
        "voice_rewrite",
        "watch",
        "wander",
        "dsh_workbench",
        "dsh_wrapup",
        "super_split",
        "super_work",
        "super_merge",
        "bench_plan",
        "bench_window",
        "bench_review",
        "bench_rework",
        "bench_ask",
        "bench_ask_json",
        "bench_research",
        "bench_learn",
        "bench_interview",
        "bench_skill_manager",
        "bench_skill_intent",
        "bench_skill_layout",
        "bench_skill_no_ai",
        "bench_skill_assets",
        "bench_skill_testing",
        "bench_skill_report",
        "bench_skill_team",
        "bench_skill_visual_review",
        "bench_skill_data",
        "bench_skill_editor",
        "bench_skill_game",
        "bench_skill_dashboard",
        "bench_skill_ai_features",
        "bench_skill_attack",
        "bench_skill_audio",
        "bench_skill_brand",
        "bench_skill_chat_role",
        "bench_skill_cjk_type",
        "bench_skill_coding",
        "bench_skill_commercial",
        "bench_skill_content",
        "bench_skill_education",
        "bench_skill_estimate",
        "bench_skill_handoff",
        "bench_skill_interaction",
        "bench_skill_interview",
        "bench_skill_mobile",
        "bench_skill_motion3d",
        "bench_skill_onboarding",
        "bench_skill_product",
        "bench_skill_productivity",
        "bench_skill_research",
        "bench_skill_retro",
        "bench_skill_security",
        "bench_skill_sim",
        "bench_skill_storage",
        "bench_evolve",
        "bench_pitch",
        "bench_vote",
        "bench_attack",
        "bench_hero",
        "bench_cite",
        "bench_look",
        "describe_screen",
    }
    assert rt.collab_pipeline == [
        "decompose",
        "volunteer",
        "assign",
        "discuss",
        "work",
        "cross_review",
        "rework",
        "accept",
        "merge",
        "reveal",
    ]
    assert rt.effort_check.enabled and rt.effort_check.redo
    # 每个档位的全部上桌模型都能坐下（一个当统筹）；媒体模型（seat: false）不占座位
    for plan in cfg.routing.plans.values():
        tier_models = [m for m in cfg.models.enabled if m.seat and m.tier in plan.tiers]
        assert rt.min_members + 1 <= len(tier_models) <= rt.seats + 1
    assert len(cfg.personas.codes) >= rt.seats


def test_repo_config_has_both_channel_kinds():
    cfg = load_config()
    kinds = {c.kind for c in cfg.models.channels.values()}
    assert {"aggregator", "direct"} <= kinds
    # 每个模型都至少能经由 OpenRouter 调用（只在本机跑的本地模型除外，如 ComfyUI 出图）
    for m in cfg.models.models:
        if all(cfg.models.channels[r.channel].kind == "local" for r in m.routes):
            assert not m.enabled, m.id  # 本地模型默认关，装好后在本机打开
            continue
        if not m.seat and not set(m.tags) & MAKER_TAGS:
            continue  # 感官的看 / 听工具模型：只在官方渠道有，没有 key 时感官退回上桌模型
        if not m.seat and not m.enabled:
            continue  # 只在自家订阅渠道有的工具模型（如订阅出图）：默认关，填了 key 再在本机打开
        assert any(r.channel == "openrouter" for r in m.routes), m.id


def test_route_price_falls_back_to_model_price():
    m = load_config().models.get("gemini-3.8-flash")
    assert m.price_for(m.routes[0]) == m.price


# --- 文件级错误 ---------------------------------------------------------------


def test_missing_file(config_dir):
    (config_dir / "personas.yaml").unlink()
    expect_error(config_dir, "找不到配置文件", "personas.yaml")


def test_invalid_yaml(config_dir):
    (config_dir / "models.yaml").write_text("models: [unclosed", encoding="utf-8")
    expect_error(config_dir, "models.yaml", "YAML")


def test_top_level_must_be_mapping(config_dir):
    (config_dir / "roundtable.yaml").write_text("- a\n- b\n", encoding="utf-8")
    expect_error(config_dir, "roundtable.yaml", "顶层")


# --- models.yaml -------------------------------------------------------------


def test_duplicate_model_id(config_dir):
    edit(config_dir, "models.yaml", lambda d: d["models"].append(dict(d["models"][0])))
    expect_error(config_dir, "模型 id 重复")


def test_unknown_tag(config_dir):
    edit(config_dir, "models.yaml", lambda d: d["models"][0]["tags"].append("cooking"))
    expect_error(config_dir, "未知标签", "cooking")


def test_unknown_channel(config_dir):
    def change(d):
        d["models"][0]["routes"].append({"channel": "nowhere", "model": "x"})

    edit(config_dir, "models.yaml", change)
    expect_error(config_dir, "未定义的渠道", "nowhere")


def test_duplicate_channel_in_routes(config_dir):
    def change(d):
        d["models"][0]["routes"].append(dict(d["models"][0]["routes"][0]))

    edit(config_dir, "models.yaml", change)
    expect_error(config_dir, "渠道不能重复")


def test_model_needs_a_route(config_dir):
    edit(config_dir, "models.yaml", lambda d: d["models"][0].update(routes=[]))
    expect_error(config_dir, "models.0.routes")


@pytest.mark.parametrize("field", ["vendor", "routes"])
def test_missing_model_field(config_dir, field):
    edit(config_dir, "models.yaml", lambda d: d["models"][0].pop(field))
    expect_error(config_dir, f"models.0.{field}")


def test_negative_price(config_dir):
    edit(config_dir, "models.yaml", lambda d: d["models"][0]["price"].update(input=-1))
    expect_error(config_dir, "models.0.price.input")


def test_typo_field_is_rejected(config_dir):
    edit(config_dir, "models.yaml", lambda d: d["models"][0].update(enabeld=False))
    expect_error(config_dir, "enabeld")


def test_bad_channel_kind(config_dir):
    edit(config_dir, "models.yaml", lambda d: d["channels"]["openai"].update(kind="proxy"))
    expect_error(config_dir, "channels.openai.kind")


def test_key_env_must_be_env_name(config_dir):
    # 防止有人把真实 key 填进 key_env
    edit(config_dir, "models.yaml", lambda d: d["channels"]["openai"].update(key_env="sk-abc"))
    expect_error(config_dir, "key_env")


def test_channel_without_key_is_allowed(config_dir):
    def change(d):
        d["channels"]["local"] = {
            "adapter": "openai_compat",
            "kind": "local",
            "base_url": "http://localhost:11434/v1",
            "key_env": None,
        }

    edit(config_dir, "models.yaml", change)
    assert load_config(config_dir).models.channels["local"].key_env is None


# --- roundtable.yaml ---------------------------------------------------------


@pytest.mark.parametrize(
    "change, fragment",
    [
        (lambda d: d.update(seats=1), "seats"),
        (lambda d: d.update(reviews_per_answer=0), "reviews_per_answer"),
        (lambda d: d.update(min_members=13), "min_members"),
        (lambda d: d["budget"].update(monthly_usd=0), "budget.monthly_usd"),
        (lambda d: d["budget"].update(daily_usd=-1), "budget.daily_usd"),
        (lambda d: d["budget"].pop("monthly_usd"), "budget.monthly_usd"),
        (lambda d: d["budget"].update(warn_ratio=1.2), "budget.warn_ratio"),
        (lambda d: d.update(token_threshold=-5), "token_threshold"),
        (lambda d: d.update(channel_mode="cheapest"), "channel_mode"),
        (lambda d: d["prompts"].update(answer="latest"), "v1"),
        (lambda d: d.update(pipeline=["answer", "answer"]), "不能重复"),
        (lambda d: d.update(pipeline=[]), "pipeline"),
        (lambda d: d["coordinator"].update(strategy="fixed", fixed_id=None), "fixed_id"),
        (lambda d: d["request"].update(failover_rounds=0), "failover_rounds"),
    ],
)
def test_invalid_roundtable(config_dir, change, fragment):
    edit(config_dir, "roundtable.yaml", change)
    expect_error(config_dir, "roundtable.yaml", fragment)


def test_daily_cap_can_be_disabled(config_dir):
    edit(config_dir, "roundtable.yaml", lambda d: d["budget"].update(daily_usd=None))
    assert load_config(config_dir).roundtable.budget.daily_usd is None


def test_channel_mode_defaults_to_auto(config_dir):
    edit(config_dir, "roundtable.yaml", lambda d: d.pop("channel_mode"))
    assert load_config(config_dir).roundtable.channel_mode == "auto"


@pytest.mark.parametrize("mode", ["openrouter", "direct", "auto"])
def test_channel_modes_accepted(config_dir, mode):
    edit(config_dir, "roundtable.yaml", lambda d: d.update(channel_mode=mode))
    assert load_config(config_dir).roundtable.channel_mode == mode


# --- personas.yaml 与交叉校验 -------------------------------------------------


def test_duplicate_codes(config_dir):
    edit(config_dir, "personas.yaml", lambda d: d.update(codes=["甲", "甲", "乙", "丙"]))
    expect_error(config_dir, "代号不能重复")


def test_codes_fewer_than_seats(config_dir):
    edit(config_dir, "personas.yaml", lambda d: d.update(codes=["甲", "乙", "丙", "丁"]))
    expect_error(config_dir, "代号池", "座位数")


def test_fixed_coordinator_must_exist(config_dir):
    edit(
        config_dir,
        "roundtable.yaml",
        lambda d: d["coordinator"].update(strategy="fixed", fixed_id="ghost"),
    )
    expect_error(config_dir, "ghost")


def test_persona_for_unknown_model(config_dir):
    edit(config_dir, "personas.yaml", lambda d: d.update(personas={"ghost": {"nickname": "x"}}))
    expect_error(config_dir, "personas", "ghost")


# --- 档位 ---------------------------------------------------------------------


def test_tier_values(config_dir):
    edit(config_dir, "models.yaml", lambda d: d["models"][0].update(tier="premium"))
    expect_error(config_dir, "models.0.tier")


def test_enabled_model_needs_tier(config_dir):
    edit(config_dir, "models.yaml", lambda d: d["models"][0].pop("tier", None))
    expect_error(config_dir, "缺少 tier")


def test_disabled_model_may_omit_tier(config_dir):
    edit(config_dir, "models.yaml", lambda d: d["models"][0].pop("tier", None))
    edit(config_dir, "models.yaml", lambda d: d["models"][0].update(enabled=False))
    assert load_config(config_dir).models.models[0].tier is None


@pytest.mark.parametrize("vendor", ["OpenAI", "Anthropic", "Google", "xAI", "DeepSeek", "Alibaba"])
def test_repo_vendors_have_flagship_and_budget(vendor):
    seated = [m for m in load_config().models.models if m.vendor == vendor and m.seat]
    tiers = sorted(m.tier for m in seated)
    assert tiers == ["budget", "flagship"]


def test_gemini_pro_prefers_google_direct():
    pro = next(
        m for m in load_config().models.models if m.vendor == "Google" and m.tier == "flagship"
    )
    assert [r.channel for r in pro.routes] == ["google", "openrouter"]


MAKER_TAGS = {"image_gen", "image_edit", "tts", "stt", "video_gen", "music_gen"}
SENSE_TAGS = {"vision", "video_in", "audio_in", "zh"}


def test_perception_tool_models_only_look_and_listen():
    """不上桌的感官工具模型（docs/PERCEPTION.md）：只有看 / 听标签，按 token 计价。"""
    all_tools = [m for m in load_config().models.models if not m.seat]
    sense = [m for m in all_tools if not set(m.tags) & MAKER_TAGS]
    assert sense and all(set(m.tags) <= SENSE_TAGS and m.price and m.tier for m in sense)
    assert any("audio_in" in m.tags for m in sense) and any("video_in" in m.tags for m in sense)


def test_tool_models_have_no_seat_and_image_gen():
    all_tools = [m for m in load_config().models.models if not m.seat]
    tools = [m for m in all_tools if set(m.tags) & MAKER_TAGS]
    media_tags = MAKER_TAGS
    assert tools and all(media_tags & set(m.tags) and m.tier for m in tools)
    # 媒体模型按秒 / 分钟 / 字符计价，或（图像）按 token 计价并给出一张图的典型 token 数
    assert all(m.media_price or m.image_tokens or m.speech_tokens_per_char for m in tools)
    for kind_tag in ("image_gen", "tts", "stt", "video_gen"):
        assert any(kind_tag in m.tags for m in tools), kind_tag


def test_limits_defaults_and_validation(config_dir):
    cfg = load_config()
    assert cfg.roundtable.request.max_concurrent == 6
    assert cfg.roundtable.request.requests_per_minute is None
    assert cfg.roundtable.limits.max_running_sessions == 3
    edit(config_dir, "roundtable.yaml", lambda d: d["request"].update(max_concurrent=0))
    expect_error(config_dir, "request.max_concurrent")
    edit(config_dir, "roundtable.yaml", lambda d: d["request"].update(max_concurrent=2))
    edit(config_dir, "roundtable.yaml", lambda d: d["limits"].update(max_running_sessions=0))
    expect_error(config_dir, "limits.max_running_sessions")


def test_default_tts_voices_are_set_per_model():
    """两个语音合成模型各自的默认音色写在 params 里（覆盖全局默认）。"""
    models = load_config().models
    assert models.get("gemini-3.8-flash-tts").params["voice"] == "Zephyr"
    assert models.get("qwen-audio-3.0-tts-flash").params["voice"] == "loongjohn"
    # 2026-10-29 实测：Gemini 语音只接受 pcm；千问 Plus 只有 longanlingxin / longanlufeng
    assert models.get("gemini-3.8-flash-tts").params["response_format"] == "pcm"
    assert models.get("qwen-audio-3.0-tts-plus").params["voice"] == "longanlingxin"


def test_member_voices_must_name_speech_models(config_dir):
    edit(config_dir, "personas.yaml", lambda d: d["voices"].update(Google={"gpt-image-2": "Kore"}))
    expect_error(config_dir, "voices.Google", "gpt-image-2")


# --- 本机覆盖文件 <名字>.local.yaml -----------------------------------------------


def test_local_override_merges_over_repo_config(config_dir, monkeypatch):
    monkeypatch.delenv(NO_LOCAL_ENV)
    base = load_config(config_dir).roundtable.evolution
    (config_dir / "roundtable.local.yaml").write_text(
        "evolution:\n  enabled: true\n  implement:\n    enabled: true\n", encoding="utf-8"
    )
    merged = load_config(config_dir).roundtable.evolution
    assert merged.enabled and merged.implement.enabled
    # 没写的字段保持仓库里的值
    assert merged.topic == base.topic
    assert merged.implement.base_branch == base.implement.base_branch


def test_local_override_errors_name_both_files(config_dir, monkeypatch):
    monkeypatch.delenv(NO_LOCAL_ENV)
    (config_dir / "roundtable.local.yaml").write_text("evolution:\n  bogus: 1\n", encoding="utf-8")
    expect_error(config_dir, "roundtable.local.yaml", "evolution.bogus")


def test_local_override_ignored_in_tests(config_dir):
    (config_dir / "roundtable.local.yaml").write_text("evolution:\n  bogus: 1\n", encoding="utf-8")
    load_config(config_dir)


def test_deep_merge_replaces_lists_and_scalars():
    merged = deep_merge({"a": {"b": 1, "c": [1, 2]}, "d": 1}, {"a": {"c": [3]}, "d": 2})
    assert merged == {"a": {"b": 1, "c": [3]}, "d": 2}


def test_model_switches_turn_a_model_on_from_the_local_file(config_dir, monkeypatch):
    monkeypatch.delenv(NO_LOCAL_ENV)
    off = [m.id for m in load_config(config_dir).models.models if not m.enabled]
    assert off  # 仓库里有默认关掉的模型（如本地出图）
    (config_dir / "models.local.yaml").write_text(
        f"model_switches:\n  {off[0]}: true\n", encoding="utf-8"
    )
    models = load_config(config_dir).models
    assert models.get(off[0]).enabled
    # 只改开关，模型列表的其他内容不受影响（列表合并时整体替换的问题不会出现）
    assert len(models.models) == len(load_config().models.models)


def test_model_switches_reject_unknown_ids(config_dir):
    edit(config_dir, "models.yaml", lambda d: d.update(model_switches={"no-such-model": True}))
    expect_error(config_dir, "model_switches", "no-such-model")


def test_model_params_override_one_models_params_from_the_local_file(config_dir, monkeypatch):
    monkeypatch.delenv(NO_LOCAL_ENV)
    (config_dir / "models.local.yaml").write_text(
        "model_switches:\n  pc-tts: true\n"
        "model_params:\n  pc-tts:\n    path: api/v1/tts\n    request: form\n",
        encoding="utf-8",
    )
    model = load_config(config_dir).models.get("pc-tts")
    assert model.enabled and model.params["path"] == "api/v1/tts"
    assert model.params["request"] == "form" and model.params["timeout_s"] == 300  # 其余保留


def test_model_params_reject_unknown_ids(config_dir):
    edit(config_dir, "models.yaml", lambda d: d.update(model_params={"no-such-model": {"a": 1}}))
    expect_error(config_dir, "model_params", "no-such-model")


def test_moment_photos_local_only_defaults_off():
    rules = load_config().roundtable.media.moment_photos
    assert rules.local_only is False
    assert set(rules.tag_subjects) == {"none", "part", "full"}
