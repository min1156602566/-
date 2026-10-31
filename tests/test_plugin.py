from __future__ import annotations

import time

import pytest

from nonebot.adapters.onebot.v11 import (
    GroupMessageEvent,
    Message,
    MessageSegment,
    PrivateMessageEvent,
)
from nonebot.adapters.onebot.v11.event import Sender

from src.plugins.march7th import (
    _chat_rule,
    _display_name,
    _is_chat_target,
    _last_reply_at,
    _session_key,
    _strip_name_prefix,
    plugin_config,
)

NOW = int(time.time())


def _group(text: str, *, to_me: bool = False, card: str | None = "小开拓者") -> GroupMessageEvent:
    message = Message(text) if text else Message()
    return GroupMessageEvent(
        time=NOW,
        self_id=10000,
        post_type="message",
        sub_type="normal",
        user_id=20001,
        message_type="group",
        message_id=30001,
        message=message,
        original_message=message,
        raw_message=text,
        font=0,
        sender=Sender(user_id=20001, nickname="开拓者", card=card),
        to_me=to_me,
        group_id=40001,
    )


def _private(text: str) -> PrivateMessageEvent:
    message = Message(text) if text else Message()
    return PrivateMessageEvent(
        time=NOW,
        self_id=10000,
        post_type="message",
        sub_type="friend",
        user_id=20001,
        message_type="private",
        message_id=30002,
        message=message,
        original_message=message,
        raw_message=text,
        font=0,
        sender=Sender(user_id=20001, nickname="开拓者"),
    )


@pytest.fixture(autouse=True)
def _clear_cooldown() -> None:
    _last_reply_at.clear()
    yield
    _last_reply_at.clear()


def test_private_message_is_chat_target() -> None:
    assert _is_chat_target(_private("在吗"))


def test_group_requires_mention_or_name_prefix() -> None:
    assert not _is_chat_target(_group("今天天气不错"))
    assert _is_chat_target(_group("今天天气不错", to_me=True))
    assert _is_chat_target(_group("三月七在吗"))


def test_self_message_is_ignored() -> None:
    event = _group("三月七在吗")
    event.user_id = event.self_id
    assert not _is_chat_target(event)


def test_session_key_groups_by_conversation() -> None:
    assert _session_key(_group("三月七你好")) == "group:40001"
    assert _session_key(_private("你好")) == "private:20001"


def test_strip_name_prefix() -> None:
    assert _strip_name_prefix("三月七：你好呀") == "你好呀"
    assert _strip_name_prefix("三月七 你好呀") == "你好呀"
    assert _strip_name_prefix("你好呀") == "你好呀"


def test_display_name_prefers_group_card() -> None:
    assert _display_name(_group("hi")) == "小开拓者"
    assert _display_name(_private("hi")) == "开拓者"


def test_chat_rule_ignores_commands() -> None:
    assert not _chat_rule(_private("重置对话"))
    assert not _chat_rule(_private("三月七帮助"))


def test_chat_rule_respects_cooldown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plugin_config, "march7th_cooldown_seconds", 10.0)
    event = _private("你好")
    assert _chat_rule(event)
    _last_reply_at[_session_key(event)] = time.monotonic()
    assert not _chat_rule(event)


def test_chat_rule_ignores_empty_and_cq_only() -> None:
    assert not _chat_rule(_private("[CQ:face,id=1]"))
    assert not _chat_rule(_private(""))


def test_chat_rule_accepts_image_only_message() -> None:
    event = _private("")
    event.message = Message(MessageSegment.image(file="https://example.com/a.png"))
    assert _chat_rule(event)


def test_group_disabled_blocks_group_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plugin_config, "march7th_enable_group", False)
    assert not _is_chat_target(_group("三月七在吗", to_me=True))


def test_private_disabled_blocks_private_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plugin_config, "march7th_enable_private", False)
    assert not _is_chat_target(_private("在吗"))
