from __future__ import annotations

import time

from nonebot import get_driver, on_command, on_message, on_notice
from nonebot.adapters.onebot.v11 import (
    Bot,
    GroupMessageEvent,
    Message,
    MessageEvent,
    MessageSegment,
    NoticeEvent,
    PokeNotifyEvent,
)
from nonebot.log import logger
from nonebot.matcher import Matcher
from nonebot.plugin import PluginMetadata
from nonebot.rule import Rule

from march7th_core.config import Config
from march7th_core.llm import LLMError, close_client, generate_reply
from march7th_core.memory import ConversationMemory
from march7th_core.text import clean_reply, extract_text, sanitize_input, split_reply

from .config import plugin_config

__plugin_meta__ = PluginMetadata(
    name="三月七 QQ 聊天",
    description="以崩坏：星穹铁道的三月七身份陪聊的 QQ 机器人插件",
    usage="私聊直接说话；群聊 @机器人 或以「三月七」开头；发送「重置对话」清空记忆",
    type="application",
    config=Config,
    supported_adapters={"~onebot.v11"},
)

memory = ConversationMemory(max_turns=plugin_config.march7th_max_history_turns)
_last_reply_at: dict[str, float] = {}
_NAME_PREFIXES = ("三月七", "三月七：", "三月七:")

HELP_TEXT = (
    "嘿嘿，找我有事吗？\n"
    "私聊直接跟我说话就行，群聊记得 @我 或者用「三月七」开头。\n"
    "说「重置对话」可以让我忘掉之前的聊天记录。"
)


def _session_key(event: MessageEvent) -> str:
    if isinstance(event, GroupMessageEvent):
        return f"group:{event.group_id}"
    return f"private:{event.user_id}"


def _display_name(event: MessageEvent) -> str:
    sender = getattr(event, "sender", None)
    if sender is not None:
        name = getattr(sender, "card", None) or getattr(sender, "nickname", None)
        if name:
            return str(name)
    return str(event.user_id)


def _strip_name_prefix(text: str) -> str:
    for prefix in _NAME_PREFIXES:
        if text.startswith(prefix):
            return text[len(prefix) :].lstrip(" ，,、:：")
    return text


def _is_chat_target(event: MessageEvent) -> bool:
    if event.user_id == event.self_id:
        return False
    if isinstance(event, GroupMessageEvent):
        if not plugin_config.march7th_enable_group:
            return False
        if event.is_tome():
            return True
        text = extract_text(event.get_message()).lstrip()
        return text.startswith("三月七")
    return plugin_config.march7th_enable_private


def _under_cooldown(key: str) -> bool:
    cooldown = plugin_config.march7th_cooldown_seconds
    if cooldown <= 0:
        return False
    last = _last_reply_at.get(key)
    return last is not None and time.monotonic() - last < cooldown


def _mark_replied(key: str) -> None:
    _last_reply_at[key] = time.monotonic()
    if len(_last_reply_at) > 5000:
        cutoff = time.monotonic() - max(plugin_config.march7th_cooldown_seconds, 60)
        stale = [k for k, ts in _last_reply_at.items() if ts < cutoff]
        for k in stale:
            _last_reply_at.pop(k, None)


def _chat_rule(event: MessageEvent) -> bool:
    if not _is_chat_target(event):
        return False
    text = sanitize_input(extract_text(event.get_message()), plugin_config.march7th_max_input_chars)
    if not text:
        return False
    if text.startswith(("重置对话", "清空记忆", "重开", "三月七帮助", "三月七help")):
        return False
    return not _under_cooldown(_session_key(event))


chat = on_message(rule=Rule(_chat_rule), priority=50, block=True)


@chat.handle()
async def _(bot: Bot, event: MessageEvent, matcher: Matcher) -> None:
    key = _session_key(event)
    text = _strip_name_prefix(extract_text(event.get_message()))
    text = sanitize_input(text, plugin_config.march7th_max_input_chars)
    if not text:
        return

    reply = ""
    try:
        async with memory.lock(key):
            history = [(turn.role, turn.content) for turn in memory.history(key)]
            try:
                answer = await generate_reply(plugin_config, history, text)
            except LLMError as exc:
                logger.warning("march7th reply failed: {}", exc)
                await matcher.send("呜……我这边脑袋突然卡住了，等会儿再聊好不好？")
                return
            reply = clean_reply(answer, plugin_config.march7th_max_reply_chars)
            if reply:
                memory.append(key, text, reply)
                _mark_replied(key)
    finally:
        memory.drop_lock(key)

    if not reply:
        return

    message = Message()
    if isinstance(event, GroupMessageEvent):
        message += MessageSegment.reply(event.message_id)
    for chunk in split_reply(reply, 160):
        message += MessageSegment.text(chunk)
    await matcher.send(message)


reset_cmd = on_command("重置对话", aliases={"清空记忆", "重开"}, priority=5, block=True)


@reset_cmd.handle()
async def _(event: MessageEvent) -> None:
    key = _session_key(event)
    memory.reset(key)
    _last_reply_at.pop(key, None)
    await reset_cmd.finish(f"好啦{_display_name(event)}，之前聊的那些我暂时都收进相机里啦，我们重新开始聊吧！")


help_cmd = on_command("三月七帮助", aliases={"三月七help", "聊天帮助"}, priority=5, block=True)


@help_cmd.handle()
async def _() -> None:
    await help_cmd.finish(HELP_TEXT)


poke = on_notice(priority=20, block=False)


@poke.handle()
async def _(bot: Bot, event: NoticeEvent) -> None:
    if not isinstance(event, PokeNotifyEvent):
        return
    if event.target_id != event.self_id or event.user_id == event.self_id:
        return
    if _under_cooldown(f"poke:{event.user_id}"):
        return
    _mark_replied(f"poke:{event.user_id}")
    await poke.send("诶诶？戳我干嘛呀，有事就直接说嘛！")


@get_driver().on_shutdown
async def _shutdown() -> None:
    await close_client()
