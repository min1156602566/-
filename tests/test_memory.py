from __future__ import annotations

import asyncio

from march7th_core.memory import ConversationMemory


def test_memory_keeps_bounded_turns() -> None:
    memory = ConversationMemory(max_turns=2)
    memory.append("group:1", "a", "b")
    memory.append("group:1", "c", "d")
    memory.append("group:1", "e", "f")
    turns = memory.history("group:1")
    assert [turn.content for turn in turns] == ["c", "d", "e", "f"]


def test_memory_zero_turns_disables_history() -> None:
    memory = ConversationMemory(max_turns=0)
    memory.append("private:1", "hello", "hi")
    assert memory.history("private:1") == []


def test_memory_reset_and_eviction() -> None:
    memory = ConversationMemory(max_sessions=2, max_turns=1)
    memory.append("a", "1", "2")
    memory.append("b", "3", "4")
    memory.append("c", "5", "6")
    assert memory.session_count() == 2
    assert memory.history("a") == []
    memory.reset("b")
    assert memory.history("b") == []


def test_memory_lock_is_stable_per_key() -> None:
    memory = ConversationMemory()

    async def run() -> None:
        lock_a = memory.lock("x")
        lock_b = memory.lock("x")
        assert lock_a is lock_b
        async with lock_a:
            assert lock_a.locked()
        memory.drop_lock("x")
        assert memory.lock("x") is not lock_a

    asyncio.run(run())


def test_group_activity_window_tracks_proactive_speaks() -> None:
    from march7th_core.memory import GroupActivity

    activity = GroupActivity(window_size=3)
    for _ in range(3):
        activity.record_message()
        activity.record_speak()
    assert activity.recent_speak_count() == 3
    for _ in range(3):
        activity.record_message()
    assert activity.recent_speak_count() == 0


def test_group_activity_question_streak() -> None:
    from march7th_core.memory import GroupActivity

    activity = GroupActivity()
    activity.record_message()
    activity.record_speak(asked_question=True)
    assert activity.bot_question_streak == 1
    activity.record_message()
    activity.record_speak(asked_question=False)
    assert activity.bot_question_streak == 0


def test_group_activity_quiet_detection() -> None:
    from march7th_core.memory import GroupActivity

    activity = GroupActivity()
    assert activity.is_quiet()
    activity.record_message(now=1000.0)
    assert activity.is_quiet(threshold_seconds=60, now=1030.0) is False
    assert activity.is_quiet(threshold_seconds=60, now=1100.0) is True
