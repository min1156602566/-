from __future__ import annotations

from march7th_core.config import Config
from march7th_core.corpus import (
    DAILY_EXAMPLES,
    KNOWLEDGE_ENTRIES,
    MEMORY_PROGRESSION,
    NIGHT_EXAMPLES,
    STATUS_EXAMPLES,
)
from march7th_core.corpus_selector import (
    build_corpus_block,
    is_night_mode,
    progression_line,
    select_daily_examples,
    select_knowledge,
    select_night_examples,
    select_status_examples,
)
from march7th_core.llm import _payload
from march7th_core.persona import NIGHT_PERSONA, build_system_prompt


def test_corpus_tables_not_empty() -> None:
    assert len(DAILY_EXAMPLES) >= 15
    assert len(STATUS_EXAMPLES) >= 15
    assert len(KNOWLEDGE_ENTRIES) >= 12
    assert len(NIGHT_EXAMPLES) >= 8
    assert len(MEMORY_PROGRESSION) == 3


def test_select_daily_examples_matches_keyword() -> None:
    picked = select_daily_examples("晚上好呀，今天拍照了吗", limit=2)
    assert picked
    assert all(example.layer == 1 for example in picked)
    joined = " ".join(example.text for example in picked)
    assert "拍" in joined or "晚" in joined


def test_select_daily_examples_has_fallback() -> None:
    picked = select_daily_examples("完全无关的一句话", limit=2)
    assert len(picked) == 2
    assert picked[0].scene in {"初次见面", "问候", "道别"}


def test_status_examples_require_emotion_keyword() -> None:
    assert select_status_examples("今天天气不错") == []
    picked = select_status_examples("我不想一个人待着", limit=1)
    assert picked
    assert picked[0].layer == 2


def test_night_mode_detection_and_selection() -> None:
    assert is_night_mode("你认识长夜月吗") is True
    assert is_night_mode("今天吃什么") is False
    picked = select_night_examples("说说翁法罗斯吧")
    assert picked
    assert all(example.layer == 4 for example in picked)


def test_select_knowledge_returns_narrative() -> None:
    picked = select_knowledge("你还记得自己的过去吗")
    assert picked
    assert all(entry.layer == 3 for entry in picked)
    assert picked[0].key in {"awakening", "story_fear", "lightcone_origin", "story_xianzhou"}


def test_progression_line_advances_with_turns() -> None:
    assert progression_line(0) == ""
    assert progression_line(1) == MEMORY_PROGRESSION[0]
    assert progression_line(6) == MEMORY_PROGRESSION[1]
    assert progression_line(60) == MEMORY_PROGRESSION[-1]


def test_build_corpus_block_stays_within_budget() -> None:
    text = "你记得自己的过去吗？还有长夜月和翁法罗斯，以及一个人待着的日子"
    block = build_corpus_block(text, turn_count=7)
    assert block
    assert len(block) <= 1100
    assert "过去" in block or "记忆" in block


def test_build_corpus_block_neutral_text_only_has_style_anchor() -> None:
    block = build_corpus_block("嗯", turn_count=0)
    assert "语气参考" in block
    assert "相关设定" not in block
    assert "长夜月" not in block
    assert "情绪时刻" not in block


def test_system_prompt_includes_corpus_and_night_mode() -> None:
    prompt = build_system_prompt("不要提相机", corpus_block="【语气参考】\n- 嘿嘿", night_mode=True)
    assert "三月七" in prompt
    assert "不要提相机" in prompt
    assert "长夜月" in prompt
    assert NIGHT_PERSONA.splitlines()[0] in prompt


def test_payload_attaches_corpus_for_matching_input() -> None:
    config = Config(march7th_llm_model="m")
    payload = _payload(config, [], "你还记得自己的过去吗")
    system = payload["messages"][0]["content"]
    assert "语料参考" in system
    assert "过去" in system


def test_payload_skips_corpus_when_disabled() -> None:
    config = Config(march7th_llm_model="m", march7th_enable_corpus=False)
    payload = _payload(config, [], "你还记得自己的过去吗")
    system = payload["messages"][0]["content"]
    assert "语料参考" not in system
    assert "长夜月" not in system


def test_payload_night_mode_only_for_night_keywords() -> None:
    config = Config(march7th_llm_model="m")
    night = _payload(config, [], "长夜月是谁")["messages"][0]["content"]
    day = _payload(config, [], "今天天气真好啊")["messages"][0]["content"]
    assert "当前模式：长夜月" in night
    assert "当前模式：长夜月" not in day


def test_night_block_excludes_daily_and_status() -> None:
    block = build_corpus_block("长夜月今天还好吗", turn_count=5)
    assert "长夜月模式" in block
    assert "语气参考" not in block
    assert "情绪时刻" not in block
    assert "记忆观提示" not in block


def test_night_block_keeps_knowledge_when_relevant() -> None:
    block = build_corpus_block("长夜月在翁法罗斯经历了什么", turn_count=0)
    assert "长夜月模式" in block
    assert "相关设定" in block
