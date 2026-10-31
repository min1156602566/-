from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Turn:
    role: str
    content: str


class ConversationMemory:
    """Bounded per-conversation history, safe for a single event loop."""

    def __init__(self, max_sessions: int = 2000, max_turns: int = 8) -> None:
        self._max_sessions = max_sessions
        self._max_turns = max_turns
        self._sessions: OrderedDict[str, deque[Turn]] = OrderedDict()
        self._locks: dict[str, asyncio.Lock] = {}

    def set_max_turns(self, max_turns: int) -> None:
        self._max_turns = max(0, max_turns)
        for key, turns in self._sessions.items():
            self._sessions[key] = deque(turns, maxlen=self._max_turns * 2)

    def history(self, key: str) -> list[Turn]:
        return list(self._sessions.get(key, ()))

    def append(self, key: str, user_text: str, reply: str) -> None:
        if self._max_turns <= 0:
            return
        turns = self._sessions.get(key)
        if turns is None:
            turns = deque(maxlen=self._max_turns * 2)
            self._sessions[key] = turns
        turns.append(Turn("user", user_text))
        turns.append(Turn("assistant", reply))
        self._sessions.move_to_end(key)
        while len(self._sessions) > self._max_sessions:
            oldest, _ = self._sessions.popitem(last=False)
            self._locks.pop(oldest, None)

    def reset(self, key: str) -> None:
        self._sessions.pop(key, None)

    def session_count(self) -> int:
        return len(self._sessions)

    def lock(self, key: str) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    def drop_lock(self, key: str) -> None:
        lock = self._locks.get(key)
        if lock is not None and not lock.locked():
            self._locks.pop(key, None)
