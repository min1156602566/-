from __future__ import annotations

import time

import pytest
from nonebot import get_driver
from nonebot.adapters.onebot.v11 import (
    Adapter,
    Bot,
    GroupMessageEvent,
    Message,
    PrivateMessageEvent,
)
from nonebot.adapters.onebot.v11.event import Sender
from nonebot.message import handle_event

from march7th_core.llm import LLMError
from src.plugins.march7th import _last_reply_at, activity, memory, scopes

NOW = int(time.time())


class FakeBot(Bot):
    def __init__(self) -> None:
        adapter = Adapter(get_driver())
        super().__init__(adapter, self_id="10000")
        self.sent: list[tuple[str, dict]] = []

    async def call_api(self, api: str, **data):
        self.sent.append((api, data))
        return {"message_id": 1}


@pytest.fixture()
def bot() -> FakeBot:
    fake = FakeBot()
    fake._connected = True
    return fake


@pytest.fixture(autouse=True)
def _reset_state(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.plugins.march7th import plugin_config
    monkeypatch.setattr(plugin_config, "march7th_pacing_enabled", False)
    memory._sessions.clear()
    _last_reply_at.clear()
    scopes._members.clear()
    scopes._groups.clear()
    scopes._self.clear()
    scopes._transient.clear()
    activity._groups.clear()
    yield
    memory._sessions.clear()
    _last_reply_at.clear()
    scopes._members.clear()
    scopes._groups.clear()
    scopes._self.clear()
    scopes._transient.clear()
    activity._groups.clear()


def _private_event(text: str) -> PrivateMessageEvent:
    message = Message(text)
    return PrivateMessageEvent(
        time=NOW,
        self_id=10000,
        post_type="message",
        sub_type="friend",
        user_id=20001,
        message_type="private",
        message_id=1,
        message=message,
        original_message=message,
        raw_message=text,
        font=0,
        sender=Sender(user_id=20001, nickname="开拓者"),
    )


def _group_event(text: str, *, to_me: bool = True) -> GroupMessageEvent:
    message = Message(text)
    return GroupMessageEvent(
        time=NOW,
        self_id=10000,
        post_type="message",
        sub_type="normal",
        user_id=20002,
        message_type="group",
        message_id=2,
        message=message,
        original_message=message,
        raw_message=text,
        font=0,
        sender=Sender(user_id=20002, nickname="开拓者", card="小开拓者"),
        to_me=to_me,
        group_id=40001,
    )


def _reply_text(call: tuple[str, dict]) -> str:
    segments = call[1]["message"]
    return "".join(segment.data.get("text", "") for segment in segments if segment.type == "text")


async def test_private_chat_replies_and_remembers(bot: FakeBot, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_generate(config, history, user_text, **kwargs):
        assert user_text == "你好呀"
        return "嘿嘿，新人来啦！"

    monkeypatch.setattr("src.plugins.march7th.generate_reply", fake_generate)
    await handle_event(bot, _private_event("你好呀"))

    assert len(bot.sent) == 1
    api, data = bot.sent[0]
    assert api == "send_msg"
    assert data["user_id"] == 20001
    assert "嘿嘿，新人来啦！" in _reply_text(bot.sent[0])
    assert [turn.content for turn in memory.history("private:20001")] == ["你好呀", "嘿嘿，新人来啦！"]


async def test_group_chat_uses_reply_segment(bot: FakeBot, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[tuple[str, str]]] = []

    async def fake_generate(config, history, user_text, **kwargs):
        seen.append(history)
        return "收到啦！"

    monkeypatch.setattr("src.plugins.march7th.generate_reply", fake_generate)
    await handle_event(bot, _group_event("三月七在吗"))

    assert seen == [[]]
    api, data = bot.sent[0]
    assert api == "send_msg"
    assert data["group_id"] == 40001
    segments = data["message"]
    assert segments[0].type == "reply"
    assert segments[0].data["id"] == "2"


async def test_group_chat_ignores_plain_message(bot: FakeBot, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_generate(config, history, user_text, **kwargs):
        raise AssertionError("should not be called")

    monkeypatch.setattr("src.plugins.march7th.generate_reply", fake_generate)
    await handle_event(bot, _group_event("随便聊聊", to_me=False))
    assert bot.sent == []


async def test_llm_failure_replies_friendly_fallback(bot: FakeBot, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_generate(config, history, user_text, **kwargs):
        raise LLMError("boom")

    monkeypatch.setattr("src.plugins.march7th.generate_reply", fake_generate)
    await handle_event(bot, _private_event("在吗"))

    assert len(bot.sent) == 1
    assert "脑袋突然卡住" in _reply_text(bot.sent[0])
    assert memory.history("private:20001") == []


async def test_reset_command_clears_memory(bot: FakeBot) -> None:
    memory.append("private:20001", "你好", "嘿嘿")
    await handle_event(bot, _private_event("重置对话"))

    assert memory.history("private:20001") == []
    assert len(bot.sent) == 1
    assert "重新开始" in _reply_text(bot.sent[0])


async def test_group_silence_ignores_unrelated_chatter(bot: FakeBot, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_generate(config, history, user_text, **kwargs):
        raise AssertionError("should stay silent")

    monkeypatch.setattr("src.plugins.march7th.generate_reply", fake_generate)
    await handle_event(bot, _group_event("今天天气不错", to_me=False))
    assert bot.sent == []


async def test_boundary_respected_in_context(bot: FakeBot, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    async def fake_generate(config, history, user_text, **kwargs):
        seen.append(kwargs.get("context_block", ""))
        return "好，那咱换个叫法~"

    monkeypatch.setattr("src.plugins.march7th.generate_reply", fake_generate)
    await handle_event(bot, _group_event("不要叫我小三月"))
    await handle_event(bot, _group_event("三月七在吗"))

    assert any("不要叫：小三月" in block for block in seen)


async def test_stranger_tier_defaults_per_group(bot: FakeBot, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    async def fake_generate(config, history, user_text, **kwargs):
        seen.append(kwargs.get("context_block", ""))
        return "嗯，咱在呢。"

    monkeypatch.setattr("src.plugins.march7th.generate_reply", fake_generate)
    await handle_event(bot, _group_event("三月七在吗"))
    assert any("关系：stranger" in block for block in seen)


async def test_proactive_reply_inside_follow_window(bot: FakeBot, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_generate(config, history, user_text, **kwargs):
        assert kwargs.get("group") is True
        return "拍照呀？咱也想看看~"

    monkeypatch.setattr("src.plugins.march7th.generate_reply", fake_generate)
    monkeypatch.setattr(
        "march7th_core.decision.default_rng", lambda: __import__("random").Random(1)
    )
    group_activity = activity.get("40001")
    group_activity.record_message()
    group_activity.record_speak()

    await handle_event(bot, _group_event("刚拍了几张星空的照片", to_me=False))

    assert len(bot.sent) == 1
    data = bot.sent[0][1]
    assert data["group_id"] == 40001
    segments = data["message"]
    assert all(segment.type != "reply" for segment in segments)
    assert "拍照" in _reply_text(bot.sent[0])


async def test_group_history_keeps_speaker_labels(bot: FakeBot, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.plugins.march7th import plugin_config

    monkeypatch.setattr(plugin_config, "march7th_cooldown_seconds", 0.0)
    seen: list[tuple[list[str], str]] = []

    async def fake_generate(config, history, user_text, **kwargs):
        seen.append((kwargs.get("history_speakers") or [], kwargs.get("speaker", "")))
        return "嗯嗯~"

    monkeypatch.setattr("src.plugins.march7th.generate_reply", fake_generate)
    await handle_event(bot, _group_event("三月七在吗"))
    await handle_event(bot, _group_event("三月七还没回答我"))

    speakers, current = seen[-1]
    assert current == "小开拓者"
    assert "小开拓者" in speakers


async def test_command_messages_do_not_trigger_observer(bot: FakeBot, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_generate(config, history, user_text, **kwargs):
        raise AssertionError("should not generate for commands")

    monkeypatch.setattr("src.plugins.march7th.generate_reply", fake_generate)
    await handle_event(bot, _group_event("重置对话", to_me=False))

    assert len(bot.sent) == 1
    assert "重新开始" in _reply_text(bot.sent[0])
