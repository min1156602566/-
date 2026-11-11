from __future__ import annotations

from march7th_core.scenario import (
    BEATS,
    GROUP_NAME,
    MARCH,
    MAX_MARCH_CHARS,
    MEMBERS,
    build_march_prompt,
    build_npc_prompt,
    check_march_line,
    member_by_name,
    member_list_text,
    render_transcript,
    sanitize_march_line,
    transcript_text,
)


def test_beats_reference_known_members() -> None:
    names = {member.name for member in MEMBERS} | {MARCH, "system"}
    for beat in BEATS:
        assert beat.speaker in names
        assert beat.cue


def test_scenario_opens_with_group_context_then_join_notice() -> None:
    assert not BEATS[0].is_system
    assert BEATS[1].is_system
    assert "加入了群聊" in BEATS[1].cue


def test_scenario_alternates_march_with_members() -> None:
    march_lines = sum(1 for beat in BEATS if beat.is_march)
    npc_lines = sum(
        1 for beat in BEATS if not beat.is_march and not beat.is_system
    )
    assert march_lines >= 6
    assert npc_lines >= 6
    assert march_lines + npc_lines == len(BEATS) - 1


def test_member_lookup_and_list() -> None:
    assert member_by_name("阿黎") is not None
    assert member_by_name("不存在") is None
    listing = member_list_text()
    for member in MEMBERS:
        assert member.name in listing


def test_transcript_text_marks_system_and_empty() -> None:
    assert "还没有人说话" in transcript_text([])
    text = transcript_text([("system", "三月七 加入群聊"), ("阿黎", "你好")])
    assert "（三月七 加入群聊）" in text
    assert "阿黎：你好" in text


def test_march_prompt_contains_hard_facts() -> None:
    prompt = build_march_prompt([], "打个招呼")
    assert GROUP_NAME in prompt
    assert "扫二维码" in prompt
    assert "摄影交流群" in prompt
    assert "不要带昵称前缀" in prompt


def test_march_prompt_omits_corpus_by_default() -> None:
    prompt = build_march_prompt([("阿黎", "你好")], "打个招呼")
    assert "可参考的语料" not in prompt


def test_march_prompt_can_include_corpus() -> None:
    prompt = build_march_prompt([], "你还记得自己的过去吗", use_corpus=True)
    assert "可参考的语料" in prompt


def test_npc_prompt_scoped_to_one_member() -> None:
    member = member_by_name("老周")
    assert member is not None
    prompt = build_npc_prompt(member, [], "说一句冷幽默")
    assert member.persona in prompt
    assert str(MAX_MARCH_CHARS) not in prompt


def test_sanitize_removes_invite_claim() -> None:
    line = "嗨，我是被邀请来交流拍照的"
    fixed = sanitize_march_line(line, [])
    assert "被邀请" not in fixed
    assert "扫到二维码" in fixed or "自己扫码" in fixed


def test_sanitize_strips_repeated_heyhey() -> None:
    history = [(MARCH, "嘿嘿，你好呀")]
    fixed = sanitize_march_line("嘿嘿，我也这么觉得", history)
    assert "嘿嘿" not in fixed


def test_sanitize_keeps_first_heyhey() -> None:
    fixed = sanitize_march_line("嘿嘿，你好呀", [])
    assert "嘿嘿" in fixed


def test_sanitize_replaces_copied_anchor() -> None:
    fixed = sanitize_march_line("哇——这个我可太想试试了！", [])
    assert "哇——这个我可太想试试了" not in fixed


def test_check_flags_invite_claim() -> None:
    assert "邀请" in check_march_line("我是被邀请来的", [])


def test_check_flags_duplicate_heyhey() -> None:
    history = [(MARCH, "嘿嘿，你好")]
    assert check_march_line("嘿嘿，再见", history)


def test_check_flags_copied_anchor() -> None:
    assert "照抄" in check_march_line("哇——这个我可太想试试了！", [])


def test_check_flags_repeated_line() -> None:
    history = [(MARCH, "今天天气不错。")]
    assert "一模一样" in check_march_line("今天天气不错。", history)


def test_check_passes_clean_line() -> None:
    history = [(MARCH, "大家好，我是三月七。")]
    assert check_march_line("我也想去看看。", history) == ""


def test_check_requires_name_on_first_line() -> None:
    assert "报上名字" in check_march_line("我也想去看看。", [])


def test_render_transcript_has_header_and_lines() -> None:
    text = render_transcript([("system", "三月七 加入群聊"), ("阿黎", "欢迎")])
    assert GROUP_NAME in text
    assert "群成员" in text
    assert "阿黎：欢迎" in text


def test_sanitize_strips_speaker_prefix() -> None:
    fixed = sanitize_march_line("小三月：大家好呀，我是三月七。", [])
    assert not fixed.startswith("小三月")
    assert fixed.startswith("大家好")


def test_sanitize_shortens_overlong_line() -> None:
    long_line = "每次拍照都是为了留住那些转瞬即逝的美好，照片虽不能代表全部，但每一张都是记忆的一部分呢。"
    fixed = sanitize_march_line(long_line, [(MARCH, "嘿嘿，我是三月七。")])
    assert len(fixed) <= MAX_MARCH_CHARS + 1
    assert fixed.endswith(("。", "！", "？", "…", "~", "～"))


def test_check_flags_speaker_prefix() -> None:
    note = check_march_line("小三月：咱也想去看看。", [(MARCH, "嘿嘿，我是三月七。")])
    assert "昵称前缀" in note
