from __future__ import annotations

import asyncio
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Turn:
    role: str
    content: str
    speaker: str = ""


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

    def append(self, key: str, user_text: str, reply: str, speaker: str = "") -> None:
        if self._max_turns <= 0:
            return
        turns = self._sessions.get(key)
        if turns is None:
            turns = deque(maxlen=self._max_turns * 2)
            self._sessions[key] = turns
        turns.append(Turn("user", user_text, speaker))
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


@dataclass
class GroupActivity:
    """Rolling window of group traffic used by the speak-decision module."""

    window_size: int = 20
    message_times: deque[float] = field(default_factory=deque)
    spoke_flags: deque[bool] = field(default_factory=deque)
    last_bot_speak_at: float | None = None
    last_speaker_id: str | None = None
    last_speaker_tier: str = "stranger"
    question_streak: int = 0
    bot_question_streak: int = 0

    def record_message(self, now: float | None = None) -> None:
        moment = now if now is not None else time.time()
        self.message_times.append(moment)
        self.spoke_flags.append(False)
        while len(self.message_times) > self.window_size:
            self.message_times.popleft()
        while len(self.spoke_flags) > self.window_size:
            self.spoke_flags.popleft()

    def record_speak(self, now: float | None = None, *, asked_question: bool = False) -> None:
        moment = now if now is not None else time.time()
        if self.spoke_flags:
            self.spoke_flags[-1] = True
        self.bot_question_streak = self.bot_question_streak + 1 if asked_question else 0
        self.last_bot_speak_at = moment

    def recent_speak_count(self, now: float | None = None) -> int:
        return sum(1 for flag in self.spoke_flags if flag)

    def seconds_since_last_speak(self, now: float | None = None) -> float | None:
        if self.last_bot_speak_at is None:
            return None
        moment = now if now is not None else time.time()
        return max(moment - self.last_bot_speak_at, 0.0)

    def is_quiet(self, threshold_seconds: float = 120.0, now: float | None = None) -> bool:
        if not self.message_times:
            return True
        moment = now if now is not None else time.time()
        return moment - self.message_times[-1] >= threshold_seconds


class GroupActivityBook:
    """Bounded collection of per-group rolling activity."""

    def __init__(self, max_groups: int = 500, window_size: int = 20) -> None:
        self._max_groups = max_groups
        self._window_size = window_size
        self._groups: OrderedDict[str, GroupActivity] = OrderedDict()

    def get(self, group_id: str) -> GroupActivity:
        activity = self._groups.get(group_id)
        if activity is None:
            activity = GroupActivity(window_size=self._window_size)
            self._groups[group_id] = activity
        self._groups.move_to_end(group_id)
        while len(self._groups) > self._max_groups:
            self._groups.popitem(last=False)
        return activity

    def reset(self, group_id: str) -> None:
        self._groups.pop(group_id, None)
