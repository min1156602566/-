from __future__ import annotations

import asyncio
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
from march7th_core.decision import (
    SpeakContext,
    chunk_delay,
    decide_speak,
    fit_reply,
    split_chunks,
    typing_delay,
    validate_reply,
)
from march7th_core.llm import LLMError, close_client, generate_reply
from march7th_core.memory import ConversationMemory, GroupActivityBook
from march7th_core.scopes import (
    ScopeMemory,
    apply_write,
    build_context,
    decide_write,
    render_context_block,
)
from march7th_core.text import clean_reply, extract_text, sanitize_input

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
scopes = ScopeMemory()
activity = GroupActivityBook(window_size=plugin_config.march7th_proactive_window)
_last_reply_at: dict[str, float] = {}
_NAME_PREFIXES = ("三月七", "三月七：", "三月七:")
_COMMAND_PREFIXES = ("重置对话", "清空记忆", "重开", "三月七帮助", "三月七help", "聊天帮助")

HELP_TEXT = (
    "嘿嘿，找咱有事吗？\n"
    "私聊直接说话就行，群聊记得 @咱 或者用「三月七」开头。\n"
    "说「重置对话」可以让咱忘掉之前的聊天记录。"
)


def _parse_id_set(raw: str) -> set[str]:
    return {item.strip() for item in raw.replace("，", ",").split(",") if item.strip()}


_CLOSE_PEERS = _parse_id_set(plugin_config.march7th_close_peers)
_FAMILIAR_PEERS = _parse_id_set(plugin_config.march7th_familiar_peers)
_KNOWN_PEERS = _parse_id_set(plugin_config.march7th_known_peers)


def _tier_for(user_id: int | str) -> str:
    key = str(user_id)
    if key in _CLOSE_PEERS:
        return "close"
    if key in _FAMILIAR_PEERS:
        return "familiar"
    if key in _KNOWN_PEERS:
        return "known"
    return "stranger"


def _session_key(event: MessageEvent) -> str:
    if isinstance(event, GroupMessageEvent):
        return f"group:{event.group_id}"
    return f"private:{event.user_id}"


def _scope_key(event: MessageEvent) -> tuple[str, str]:
    if isinstance(event, GroupMessageEvent):
        return str(event.group_id), str(event.user_id)
    return f"private:{event.user_id}", str(event.user_id)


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


def _record_traffic(event: MessageEvent) -> None:
    if not isinstance(event, GroupMessageEvent):
        return
    group_key = str(event.group_id)
    group_activity = activity.get(group_key)
    group_activity.record_message()
    group_activity.last_speaker_id = str(event.user_id)
    group_activity.last_speaker_tier = _tier_for(event.user_id)
    text = extract_text(event.get_message())
    if text.rstrip().endswith(("？", "?")):
        group_activity.question_streak += 1
    else:
        group_activity.question_streak = 0


def _write_memory(event: MessageEvent, text: str) -> None:
    if not plugin_config.march7th_memory_enabled or not text:
        return
    group_key, peer_id = _scope_key(event)
    if isinstance(event, GroupMessageEvent):
        scopes.ensure_member(group_key, peer_id, _display_name(event), _tier_for(event.user_id))
    decision = decide_write(
        text,
        sender_id=peer_id,
        group_id=group_key,
        is_private=not isinstance(event, GroupMessageEvent),
    )
    apply_write(
        scopes,
        decision,
        sender_id=peer_id,
        group_id=group_key,
        display_name=_display_name(event),
    )


def _context_for(event: MessageEvent, text: str, *, is_group: bool) -> str:
    if not plugin_config.march7th_memory_enabled:
        return ""
    group_key, peer_id = _scope_key(event)
    if is_group:
        scopes.ensure_member(group_key, peer_id, _display_name(event), _tier_for(event.user_id))
        keywords = [word for word in text.split() if word]
        context = build_context(
            scopes,
            group_id=group_key,
            sender_id=peer_id,
            message=text,
            keywords=keywords,
            relationship_tier=_tier_for(event.user_id),
        )
    else:
        context = build_context(
            scopes,
            group_id=group_key,
            sender_id=peer_id,
            message=text,
            keywords=[word for word in text.split() if word],
            relationship_tier="close",
        )
    return render_context_block(context)


async def _generate_checked(
    event: MessageEvent,
    text: str,
    *,
    is_group: bool,
    tier: str,
    max_chunks: int,
    question_streak: int = 0,
) -> tuple[str, float]:
    started = time.monotonic()
    context_block = _context_for(event, text, is_group=is_group)
    key = _session_key(event)
    turns = memory.history(key)
    history = [(turn.role, turn.content) for turn in turns]
    speakers = [turn.speaker for turn in turns]
    recent_replies = [
        turn.content for turn in turns if turn.role == "assistant" and turn.content
    ][-4:]

    answer = await generate_reply(
        plugin_config,
        history,
        text,
        context_block=context_block,
        group=is_group,
        speaker=_display_name(event),
        history_speakers=speakers,
    )
    reply = fit_reply(
        clean_reply(
            answer,
            plugin_config.march7th_max_reply_chars,
            speaker_names=(_display_name(event),),
        ),
        plugin_config.march7th_max_reply_chars,
    )
    if not reply:
        return "", 0.0

    attempts = plugin_config.march7th_style_retry
    for attempt in range(attempts + 1):
        verdict = validate_reply(
            reply,
            relationship_tier=tier,
            question_streak=question_streak,
            recent_replies=recent_replies,
            max_single_chars=plugin_config.march7th_style_max_single_chars,
        )
        if verdict.ok:
            break
        logger.debug("march7th style reject {}: {}", attempt, verdict.feedback())
        if attempt >= attempts:
            reply = verdict.fixed or reply
            break
        retry_context = (
            context_block
            + "\n【刚才那句不合格】"
            + verdict.feedback()
            + "\n请改写，只回一到两句短句。"
        )
        try:
            answer = await generate_reply(
                plugin_config,
                history,
                text,
                context_block=retry_context,
                group=is_group,
                speaker=_display_name(event),
                history_speakers=speakers,
                temperature=min(plugin_config.march7th_temperature + 0.05, 2.0),
            )
        except LLMError:
            break
        candidate = fit_reply(
            clean_reply(
                answer,
                plugin_config.march7th_max_reply_chars,
                speaker_names=(_display_name(event),),
            ),
            plugin_config.march7th_max_reply_chars,
        )
        if candidate:
            reply = candidate

    memory.append(key, text, reply, speaker=_display_name(event) if is_group else "")
    _mark_replied(key)
    if is_group:
        group_key, _ = _scope_key(event)
        activity.get(group_key).record_speak(asked_question=reply.rstrip().endswith(("？", "?")))
        scopes.add_group_topic(group_key, text[:20])
    return reply, time.monotonic() - started


async def _send_reply(
    matcher: Matcher,
    event: MessageEvent,
    reply: str,
    *,
    max_chunks: int,
    quote: bool,
    elapsed_model_seconds: float = 0.0,
) -> None:
    chunks = split_chunks(
        reply,
        max_chunks=min(max_chunks, plugin_config.march7th_style_max_chunks),
        limit=plugin_config.march7th_style_max_single_chars,
    )
    if not chunks:
        return

    if plugin_config.march7th_pacing_enabled:
        await asyncio.sleep(
            typing_delay(
                reply,
                elapsed_model_seconds,
                read_delay_seconds=plugin_config.march7th_read_delay_seconds,
                chars_per_second=plugin_config.march7th_typing_chars_per_second,
            )
        )

    for index, chunk in enumerate(chunks):
        message = Message()
        if quote and index == 0 and isinstance(event, GroupMessageEvent):
            message += MessageSegment.reply(event.message_id)
        message += MessageSegment.text(chunk)
        await matcher.send(message)
        if index < len(chunks) - 1 and plugin_config.march7th_pacing_enabled:
            await asyncio.sleep(
                chunk_delay(
                    low=plugin_config.march7th_chunk_delay_min,
                    high=plugin_config.march7th_chunk_delay_max,
                )
            )


def _chat_rule(event: MessageEvent) -> bool:
    if not _is_chat_target(event):
        return False
    text = sanitize_input(extract_text(event.get_message()), plugin_config.march7th_max_input_chars)
    if not text:
        return False
    if text.startswith(_COMMAND_PREFIXES):
        return False
    return not _under_cooldown(_session_key(event))


chat = on_message(rule=Rule(_chat_rule), priority=50, block=True)


@chat.handle()
async def _(bot: Bot, event: MessageEvent, matcher: Matcher) -> None:
    text = _strip_name_prefix(extract_text(event.get_message()))
    text = sanitize_input(text, plugin_config.march7th_max_input_chars)
    _record_traffic(event)
    if text:
        _write_memory(event, text)
    if not text:
        return

    key = _session_key(event)
    is_group = isinstance(event, GroupMessageEvent)
    tier = _tier_for(event.user_id) if is_group else "close"

    try:
        async with memory.lock(key):
            reply, elapsed = await _generate_checked(
                event,
                text,
                is_group=is_group,
                tier=tier,
                max_chunks=plugin_config.march7th_style_max_chunks,
            )
    except LLMError as exc:
        logger.warning("march7th reply failed: {}", exc)
        await matcher.send("呜……咱这边脑袋突然卡住了，等会儿再聊好不好？")
        return
    finally:
        memory.drop_lock(key)

    if not reply:
        return
    await _send_reply(
        matcher,
        event,
        reply,
        max_chunks=plugin_config.march7th_style_max_chunks,
        quote=is_group,
        elapsed_model_seconds=elapsed,
    )


observer = on_message(priority=60, block=False)


@observer.handle()
async def _(bot: Bot, event: MessageEvent, matcher: Matcher) -> None:
    if not isinstance(event, GroupMessageEvent):
        return
    if not plugin_config.march7th_enable_group or not plugin_config.march7th_group_silence:
        return
    if event.user_id == event.self_id:
        return
    raw = extract_text(event.get_message()).lstrip()
    if raw.startswith(_COMMAND_PREFIXES):
        return
    if _is_chat_target(event):
        return
    text = sanitize_input(raw, plugin_config.march7th_max_input_chars)
    if not text:
        return

    _record_traffic(event)
    _write_memory(event, text)

    group_key = str(event.group_id)
    group_activity = activity.get(group_key)
    speak_ctx = SpeakContext(
        is_group=True,
        is_at_me=False,
        text=text,
        recent_message_count=len(group_activity.message_times),
        recent_speak_count=group_activity.recent_speak_count(),
        seconds_since_last_speak=group_activity.seconds_since_last_speak(),
        recent_bot_spoke=group_activity.last_bot_speak_at is not None,
        group_quiet=group_activity.is_quiet(),
        current_sender_tier=group_activity.last_speaker_tier,
        history_question_streak=group_activity.question_streak,
    )
    decision = decide_speak(
        speak_ctx,
        proactive_limit=plugin_config.march7th_proactive_limit,
        follow_window_seconds=plugin_config.march7th_follow_window_seconds,
    )
    logger.debug(
        "march7th speak decision: reason={} notes={}", decision.reason, decision.notes
    )
    if not decision.should_reply or not decision.allow_proactive:
        return
    if _under_cooldown(_session_key(event)):
        return

    try:
        async with memory.lock(_session_key(event)):
            reply, elapsed = await _generate_checked(
                event,
                text,
                is_group=True,
                tier=group_activity.last_speaker_tier,
                max_chunks=decision.max_chunks,
                question_streak=group_activity.bot_question_streak,
            )
    except LLMError as exc:
        logger.warning("march7th proactive reply failed: {}", exc)
        return
    finally:
        memory.drop_lock(_session_key(event))

    if not reply:
        return
    await _send_reply(
        matcher,
        event,
        reply,
        max_chunks=decision.max_chunks,
        quote=False,
        elapsed_model_seconds=elapsed,
    )


reset_cmd = on_command("重置对话", aliases={"清空记忆", "重开"}, priority=5, block=True)


@reset_cmd.handle()
async def _(event: MessageEvent) -> None:
    key = _session_key(event)
    memory.reset(key)
    _last_reply_at.pop(key, None)
    group_key, peer_id = _scope_key(event)
    if isinstance(event, GroupMessageEvent):
        activity.reset(group_key)
    scopes.clear_transient(group_key, peer_id)
    await reset_cmd.finish(f"好啦{_display_name(event)}，之前聊的那些咱暂时都收进相机里啦，重新开始吧！")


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
    await poke.send("诶诶？戳咱干嘛呀，有事就直接说嘛！")


@get_driver().on_shutdown
async def _shutdown() -> None:
    await close_client()
