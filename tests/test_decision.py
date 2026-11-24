from __future__ import annotations

import random

from march7th_core.decision import (
    SpeakContext,
    chunk_delay,
    decide_speak,
    fit_reply,
    split_chunks,
    typing_delay,
    validate_reply,
)


def _ctx(**kwargs) -> SpeakContext:
    base = SpeakContext(is_group=True)
    for key, value in kwargs.items():
        setattr(base, key, value)
    return base


def test_default_silence_when_unrelated() -> None:
    decision = decide_speak(_ctx(text="今天午饭吃什么"), rng=random.Random(1))
    assert decision.should_reply is False
    assert decision.will.value == "silent"
    assert decision.reason == "default-silence"


def test_at_me_forces_reply() -> None:
    decision = decide_speak(_ctx(text="在吗", is_at_me=True))
    assert decision.should_reply is True
    assert decision.reason == "called"


def test_name_mention_forces_reply() -> None:
    decision = decide_speak(_ctx(text="三月七你最近怎么样"))
    assert decision.should_reply is True
    assert decision.reason == "called"


def test_interest_follows_only_in_window() -> None:
    outside = decide_speak(_ctx(text="最近拍了好多照片"), rng=random.Random(1))
    inside = decide_speak(
        _ctx(text="最近拍了好多照片", seconds_since_last_speak=30),
        rng=random.Random(1),
    )
    assert inside.should_reply is True
    assert inside.reason == "interest-follow"
    assert outside.reason == "default-silence"


def test_proactive_cooldown_silences_after_limit() -> None:
    decision = decide_speak(
        _ctx(text="拍照拍照拍照", recent_speak_count=3, proactive_limit=3),
    )
    assert decision.should_reply is False
    assert decision.reason == "proactive-cooldown"


def test_emotion_exception_breaks_cadence() -> None:
    decision = decide_speak(
        _ctx(text="又只剩一个人了", recent_speak_count=9, current_sender_tier="close"),
    )
    assert decision.should_reply is True
    assert decision.reason == "emotion-exception"
    assert decision.max_chunks == 1


def test_private_chat_always_replies() -> None:
    decision = decide_speak(_ctx(is_group=False, text="随便说点什么"))
    assert decision.should_reply is True
    assert decision.reason == "private-chat"


def test_stranger_gets_single_chunk() -> None:
    decision = decide_speak(
        _ctx(text="三月七你好", is_at_me=True, current_sender_tier="stranger"),
    )
    assert decision.max_chunks == 1


def test_typing_delay_bounded() -> None:
    assert 2.0 <= typing_delay("你好") <= 12.0
    assert typing_delay("很短", elapsed_model_seconds=99) == 0.0


def test_validate_rejects_bullet_lists() -> None:
    verdict = validate_reply("1. 先拍照\n2. 再睡觉")
    assert not verdict.ok
    assert any("分点" in reason or "序号" in reason for reason in verdict.reasons)


def test_validate_rejects_structured_essay() -> None:
    verdict = validate_reply("首先拍照，其次整理相册，总之要多记录")
    assert not verdict.ok


def test_validate_rejects_customer_blessing() -> None:
    verdict = validate_reply("祝你今天开心哦")
    assert not verdict.ok
    assert any("祝福" in reason for reason in verdict.reasons)


def test_validate_rejects_long_reply() -> None:
    verdict = validate_reply("今天天气真好呀我们一起出去拍照吧顺便吃个饭然后就回家吧" * 2)
    assert not verdict.ok
    assert any("太长" in reason for reason in verdict.reasons)


def test_validate_allows_two_short_sentences() -> None:
    verdict = validate_reply("咱也想去看看。听说那边有好多星星。")
    assert verdict.ok


def test_validate_accepts_short_casual_line() -> None:
    verdict = validate_reply("嘿嘿，咱也想去看看~")
    assert verdict.ok


def test_validate_rejects_question_streak() -> None:
    verdict = validate_reply("你也喜欢拍照吗？", question_streak=1)
    assert not verdict.ok
    assert any("追问" in reason for reason in verdict.reasons)


def test_validate_blocks_fragile_words_for_stranger() -> None:
    verdict = validate_reply("别走，我不想一个人", relationship_tier="stranger")
    assert not verdict.ok
    assert any("脆弱" in reason for reason in verdict.reasons)


def test_validate_allows_gentle_comfort_to_stranger() -> None:
    verdict = validate_reply("一个人也没关系，咱陪你聊会儿~", relationship_tier="stranger")
    assert verdict.ok


def test_validate_allows_fragile_words_for_close_peer() -> None:
    verdict = validate_reply("……别走，我不想一个人。", relationship_tier="close")
    assert verdict.ok


def test_validate_bravado_requires_signature_tone() -> None:
    verdict = validate_reply("我觉得没问题", bravado=True)
    assert not verdict.ok


def test_fit_reply_caps_length() -> None:
    assert len(fit_reply("很长" * 40, 40)) <= 40


def test_split_chunks_respects_max() -> None:
    chunks = split_chunks("第一句。第二句。第三句。第四句。第五句。", max_chunks=3, limit=6)
    assert 1 <= len(chunks) <= 3
    assert all(chunk for chunk in chunks)


def test_split_chunks_preserves_content() -> None:
    text = "本姑娘觉得拍风景和人物都很不错呢，特别是那些能让人回忆起什么的故事场景，记录下。"
    chunks = split_chunks(text, max_chunks=3, limit=20)
    assert "".join(chunks) == text
    assert len(chunks) == len(set(chunks))


def test_split_chunks_avoids_tiny_tail() -> None:
    text = "一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十"
    chunks = split_chunks(text, max_chunks=3, limit=20)
    assert all(len(chunk) >= 10 for chunk in chunks)


def test_typing_delay_uses_config_values() -> None:
    assert typing_delay("你好呀", read_delay_seconds=0.0, chars_per_second=1.0) == 3.0
    assert typing_delay("你" * 100, max_delay_seconds=5.0) == 5.0


def test_chunk_delay_within_bounds() -> None:
    values = [chunk_delay(rng=random.Random(i), low=0.8, high=2.0) for i in range(20)]
    assert all(0.8 <= value <= 2.0 for value in values)


def test_validate_rejects_near_duplicate_reply() -> None:
    verdict = validate_reply("咱也想去看看~", recent_replies=["咱也想去看看！"])
    assert not verdict.ok
    assert any("太像" in reason for reason in verdict.reasons)


def test_validate_allows_distinct_reply() -> None:
    verdict = validate_reply("嘿嘿星空好美呀~", recent_replies=["咱也想去看看！"])
    assert verdict.ok


def test_validate_keeps_negated_line_distinct() -> None:
    verdict = validate_reply("这个咱拍过", recent_replies=["这个咱没拍过"])
    assert verdict.ok
