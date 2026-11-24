from __future__ import annotations

import time

from march7th_core.scopes import (
    Scope,
    ScopeMemory,
    apply_write,
    build_context,
    decide_write,
    render_context_block,
)

GROUP_A = "40001"
GROUP_B = "40002"
OPENER = "20001"
NEWCOMER = "20002"


def _write(store: ScopeMemory, message: str, *, sender: str, group: str, name: str = "") -> None:
    decision = decide_write(message, sender_id=sender, group_id=group)
    apply_write(store, decision, sender_id=sender, group_id=group, display_name=name)


def test_boundary_claim_writes_to_member_scope() -> None:
    store = ScopeMemory()
    decision = decide_write("不要叫我小三月", sender_id=OPENER, group_id=GROUP_A)
    assert decision.scope is Scope.MEMBER
    assert decision.reason == "address-boundary"
    apply_write(store, decision, sender_id=OPENER, group_id=GROUP_A, display_name="开拓者")
    profile = store.get_member(GROUP_A, OPENER)
    assert profile is not None
    assert "小三月" in profile.forbidden_address_terms
    assert profile.sensitivity == "private"
    assert not profile.allows_term("小三月")


def test_preference_stays_with_member_not_group() -> None:
    store = ScopeMemory()
    _write(store, "我特别喜欢拍星星", sender=OPENER, group=GROUP_A, name="开拓者")
    profile = store.get_member(GROUP_A, OPENER)
    assert profile is not None
    assert any("拍星星" in tag for tag in profile.interest_tags)
    assert store.group_profile(GROUP_A).memes == []


def test_temporary_decision_goes_to_transient_with_ttl() -> None:
    store = ScopeMemory()
    decision = decide_write("今天别发图", sender_id=OPENER, group_id=GROUP_A)
    assert decision.scope is Scope.TRANSIENT
    assert decision.ttl and decision.ttl > 0
    apply_write(store, decision, sender_id=OPENER, group_id=GROUP_A)
    assert store.transients(GROUP_A, OPENER)
    later = time.time() + decision.ttl + 1
    assert store.transients(GROUP_A, OPENER, now=later) == []


def test_group_decision_does_not_become_member_fact() -> None:
    store = ScopeMemory()
    _write(store, "我们以后统一用短句汇报", sender=OPENER, group=GROUP_A, name="开拓者")
    assert store.group_profile(GROUP_A).decisions
    profile = store.get_member(GROUP_A, OPENER)
    assert profile is None or not profile.interaction_summary


def test_roleplay_message_does_not_enter_memory() -> None:
    store = ScopeMemory()
    decision = decide_write("六相冰到底是冰吗", sender_id=OPENER, group_id=GROUP_A)
    assert decision.scope is Scope.CORPUS
    apply_write(store, decision, sender_id=OPENER, group_id=GROUP_A)
    assert store.get_member(GROUP_A, OPENER) is None
    assert store.group_profile(GROUP_A).memes == []


def test_acceptance_close_peer_tone_not_inherited_by_stranger() -> None:
    store = ScopeMemory()
    store.ensure_member(GROUP_A, OPENER, "开拓者", tier="close")
    context = build_context(
        store,
        group_id=GROUP_A,
        sender_id=NEWCOMER,
        message="大家好",
        keywords=[],
    )
    block = render_context_block(context)
    assert "关系：stranger" in block
    assert "陌生群友" in block
    assert "关系：close" not in block


def test_acceptance_cross_group_tier_stays_isolated() -> None:
    store = ScopeMemory()
    store.ensure_member(GROUP_A, OPENER, "开拓者", tier="close")
    store.add_group_meme(GROUP_A, "冰封三月七")
    context = build_context(
        store,
        group_id=GROUP_B,
        sender_id=OPENER,
        message="我又来了",
        keywords=[],
    )
    block = render_context_block(context)
    assert "关系：stranger" in block
    assert "冰封三月七" not in block


def test_acceptance_group_meme_does_not_leak_across_groups() -> None:
    store = ScopeMemory()
    store.add_group_meme(GROUP_A, "冰封三月七")
    block = render_context_block(
        build_context(store, group_id=GROUP_B, sender_id=OPENER, message="嗨", keywords=[])
    )
    assert "冰封三月七" not in block


def test_acceptance_transient_expires_before_next_day() -> None:
    store = ScopeMemory()
    decision = decide_write("今天别发图", sender_id=OPENER, group_id=GROUP_A)
    apply_write(store, decision, sender_id=OPENER, group_id=GROUP_A)
    tomorrow = time.time() + 60 * 60 * 24
    block = render_context_block(
        build_context(store, group_id=GROUP_A, sender_id=OPENER, message="hi", keywords=[])
    )
    assert "别发图" in block
    context_later = build_context(store, group_id=GROUP_A, sender_id=OPENER, message="hi", keywords=[])
    assert store.transients(GROUP_A, OPENER, now=tomorrow) == []
    assert context_later is not None


def test_acceptance_self_experience_not_attributed_to_member() -> None:
    store = ScopeMemory()
    store.add_self_note(GROUP_A, "这个群短句效果更好")
    context = build_context(store, group_id=GROUP_A, sender_id=OPENER, message="hi", keywords=[])
    block = render_context_block(context)
    assert "你自己的经验" in block
    profile = store.get_member(GROUP_A, OPENER)
    assert profile is None or "短句" not in profile.interaction_summary


def test_acceptance_boundary_overrides_style() -> None:
    store = ScopeMemory()
    _write(store, "不要叫我小三月", sender=OPENER, group=GROUP_A, name="开拓者")
    block = render_context_block(
        build_context(store, group_id=GROUP_A, sender_id=OPENER, message="嗨", keywords=[])
    )
    assert "必须遵守的边界" in block
    assert "不要叫：小三月" in block


def test_acceptance_cross_peer_result_carries_source() -> None:
    store = ScopeMemory()
    _write(store, "我特别喜欢拍照", sender=NEWCOMER, group=GROUP_A, name="橘猫")
    context = build_context(
        store,
        group_id=GROUP_A,
        sender_id=OPENER,
        message="有人喜欢拍照吗",
        keywords=["拍照"],
    )
    block = render_context_block(context)
    assert "曾提过" in block
    assert "带来源" in block
    member_scope = context["member_scope"]
    assert "拍照" not in member_scope["interest_tags"]


def test_member_profile_never_expires_by_default() -> None:
    store = ScopeMemory()
    store.ensure_member(GROUP_A, OPENER, "开拓者", tier="familiar")
    profile = store.get_member(GROUP_A, OPENER)
    assert profile is not None
    assert profile.expires_at is None


def test_expired_member_profile_is_dropped_on_read() -> None:
    store = ScopeMemory()
    profile = store.ensure_member(GROUP_A, OPENER, "开拓者", tier="familiar")
    profile.expires_at = time.time() - 1
    assert store.get_member(GROUP_A, OPENER) is None


def test_forbidden_terms_accumulate_per_peer_only() -> None:
    store = ScopeMemory()
    _write(store, "不要叫我小三月", sender=OPENER, group=GROUP_A, name="开拓者")
    _write(store, "不要叫我阿七", sender=NEWCOMER, group=GROUP_A, name="橘猫")
    opener = store.get_member(GROUP_A, OPENER)
    newcomer = store.get_member(GROUP_A, NEWCOMER)
    assert opener is not None and newcomer is not None
    assert "小三月" in opener.forbidden_address_terms
    assert "小三月" not in newcomer.forbidden_address_terms


def test_transient_isolated_per_peer() -> None:
    store = ScopeMemory()
    decision = decide_write("今天别发图", sender_id=OPENER, group_id=GROUP_A)
    apply_write(store, decision, sender_id=OPENER, group_id=GROUP_A)
    assert store.transients(GROUP_A, NEWCOMER) == []


def test_clear_transient_removes_only_target() -> None:
    store = ScopeMemory()
    for peer in (OPENER, NEWCOMER):
        decision = decide_write("今天别发图", sender_id=peer, group_id=GROUP_A)
        apply_write(store, decision, sender_id=peer, group_id=GROUP_A)
    store.clear_transient(GROUP_A, OPENER)
    assert store.transients(GROUP_A, OPENER) == []
    assert store.transients(GROUP_A, NEWCOMER)


def test_topic_boundary_is_separate_from_address_boundary() -> None:
    store = ScopeMemory()
    decision = decide_write("别在群里提我过去", sender_id=OPENER, group_id=GROUP_A)
    assert decision.scope is Scope.MEMBER
    assert decision.reason == "topic-boundary"
    apply_write(store, decision, sender_id=OPENER, group_id=GROUP_A, display_name="开拓者")
    profile = store.get_member(GROUP_A, OPENER)
    assert profile is not None
    assert "过去" in profile.off_limit_topics
    assert profile.forbidden_address_terms == []
    block = render_context_block(
        build_context(store, group_id=GROUP_A, sender_id=OPENER, message="嗨", keywords=[])
    )
    assert "别聊：过去" in block


def test_address_boundary_terms_are_trimmed_and_deduped() -> None:
    decision = decide_write("不要叫我阿七就好", sender_id=OPENER, group_id=GROUP_A)
    assert decision.content == "不要叫：阿七"


def test_cross_peer_label_uses_actual_source_name() -> None:
    store = ScopeMemory()
    _write(store, "我特别喜欢拍照", sender=NEWCOMER, group=GROUP_A, name="橘猫")
    _write(store, "我特别喜欢看星星", sender="20003", group=GROUP_A, name="阿黎")
    context = build_context(
        store,
        group_id=GROUP_A,
        sender_id=OPENER,
        message="有人喜欢拍照吗",
        keywords=["拍照"],
    )
    block = render_context_block(context)
    assert "橘猫" in block
    assert "阿黎" not in block


def test_cross_peer_recall_matches_chinese_without_spaces() -> None:
    store = ScopeMemory()
    _write(store, "我特别喜欢拍照", sender=NEWCOMER, group=GROUP_A, name="橘猫")
    context = build_context(
        store,
        group_id=GROUP_A,
        sender_id=OPENER,
        message="最近谁在拍照呀",
        keywords=[],
    )
    block = render_context_block(context)
    assert "橘猫" in block
