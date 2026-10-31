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
