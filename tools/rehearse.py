"""Rehearse the real plugin pipeline against a scripted group message stream.

Unlike tools/simulate_group.py (which writes a scripted multi-character demo),
this tool drives the actual speak-decision + scope-memory + style-check path
that the QQ plugin uses, so it answers one question: would the bot speak here,
and what would it say?

Usage:
    .venv/bin/python tools/rehearse.py
    .venv/bin/python tools/rehearse.py --peer 123456:close
"""

from __future__ import annotations

import argparse
import asyncio
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import os

from dotenv import load_dotenv

from march7th_core.config import Config
from march7th_core.decision import (
    SpeakContext,
    decide_speak,
    fit_reply,
    split_chunks,
    validate_reply,
)
from march7th_core.llm import LLMError, close_client, generate_reply
from march7th_core.scopes import (
    ScopeMemory,
    apply_write,
    build_context,
    decide_write,
    render_context_block,
)
from march7th_core.text import clean_reply

STREAM: tuple[tuple[str, str, str, bool], ...] = (
    ("阿黎", "20001", "周末有人一起去外拍吗？", False),
    ("橘猫", "20002", "我刚买了新镜头，还没试过", False),
    ("阿黎", "20001", "三月七你要不要一起？", True),
    ("老周", "20003", "带相机出门太麻烦了", False),
    ("橘猫", "20002", "今天午饭吃什么好呢", False),
    ("阿黎", "20001", "有人拍过星空吗", False),
    ("橘猫", "20002", "我有点难过，最近总是一个人", False),
    ("老周", "20003", "别叫我老师傅，叫我老周", False),
    ("阿黎", "20001", "三月七你觉得拍什么题材好", True),
)


def _config() -> Config:
    load_dotenv(ROOT / ".env")
    return Config(
        march7th_llm_api_key=os.getenv("MARCH7TH_LLM_API_KEY", ""),
        march7th_llm_base_url=os.getenv("MARCH7TH_LLM_BASE_URL", "https://api.deepseek.com/v1"),
        march7th_llm_model=os.getenv("MARCH7TH_LLM_MODEL", "deepseek-chat"),
    )


def _tier(peer_id: str, tiers: dict[str, str]) -> str:
    return tiers.get(peer_id, "stranger")


async def rehearse(tiers: dict[str, str]) -> None:
    config = _config()
    store = ScopeMemory()
    group_id = "90001"
    history: list[tuple[str, str]] = []
    speakers: list[str] = []
    last_speak_at: float | None = None
    recent_speaks = 0
    rng = random.Random(7)
    clock = 0.0

    async def speak(name: str, peer: str, text: str, at_me: bool, quiet: bool) -> None:
        nonlocal last_speak_at, recent_speaks, clock
        tier = _tier(peer, tiers)
        store.ensure_member(group_id, peer, name, tier)
        apply_write(
            store,
            decide_write(text, sender_id=peer, group_id=group_id),
            sender_id=peer,
            group_id=group_id,
            display_name=name,
        )
        ctx = SpeakContext(
            is_group=True,
            is_at_me=at_me,
            text=text,
            recent_message_count=len(history),
            recent_speak_count=recent_speaks,
            seconds_since_last_speak=(
                None if last_speak_at is None else clock - last_speak_at
            ),
            group_quiet=quiet,
            current_sender_tier=tier,
        )
        decision = decide_speak(ctx, rng=rng)
        if not decision.should_reply:
            print(f"{name}：{text}")
            print(f"  -> 沉默（{decision.reason}）")
        else:
            context_block = render_context_block(
                build_context(
                    store,
                    group_id=group_id,
                    sender_id=peer,
                    message=text,
                    keywords=text.split(),
                    relationship_tier=tier,
                )
            )
            try:
                raw = await generate_reply(
                    config,
                    history,
                    text,
                    context_block=context_block,
                    group=True,
                    speaker=name,
                    history_speakers=speakers,
                )
            except LLMError as exc:
                print(f"{name}：{text}")
                print(f"  -> 生成失败（{exc}）")
                return
            reply = fit_reply(clean_reply(raw, config.march7th_max_reply_chars), config.march7th_max_reply_chars)
            verdict = validate_reply(reply, relationship_tier=tier)
            retries = 0
            while not verdict.ok and retries < config.march7th_style_retry:
                retries += 1
                retry_context = (
                    context_block
                    + "\n【刚才那句不合格】"
                    + verdict.feedback()
                    + "\n请改写，只回一到两句短句。"
                )
                raw = await generate_reply(
                    config,
                    history,
                    text,
                    context_block=retry_context,
                    group=True,
                    speaker=name,
                    history_speakers=speakers,
                    temperature=min(config.march7th_temperature + 0.05, 2.0),
                )
                candidate = fit_reply(
                    clean_reply(raw, config.march7th_max_reply_chars),
                    config.march7th_max_reply_chars,
                )
                if not candidate:
                    break
                reply = candidate
                verdict = validate_reply(reply, relationship_tier=tier)
            chunks = split_chunks(reply, max_chunks=decision.max_chunks, limit=20)
            print(f"{name}：{text}")
            flag = "通过" if verdict.ok else "拦截：" + verdict.feedback()
            suffix = f" [重试{retries}次]" if retries else ""
            print(f"  -> 回复[{decision.reason}/{tier}] {' | '.join(chunks)}  ({flag}){suffix}")
            if reply:
                history.extend([("user", text), ("assistant", reply)])
                speakers.extend([name, ""])
                last_speak_at = clock
                recent_speaks += 1
                return
        history.append(("user", text))
        speakers.append(name)

    for name, peer, text, at_me in STREAM:
        clock += 45.0
        await speak(name, peer, text, at_me, quiet=False)
        print()
    await close_client()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--peer",
        action="append",
        default=[],
        help="关系层级配置，例如 --peer 20001:close",
    )
    args = parser.parse_args()
    tiers: dict[str, str] = {}
    for item in args.peer:
        if ":" in item:
            peer, tier = item.split(":", 1)
            tiers[peer] = tier
    asyncio.run(rehearse(tiers))


if __name__ == "__main__":
    main()
