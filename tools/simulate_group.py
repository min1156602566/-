"""Run a scripted group-chat simulation for March 7th.

Scenario: March 7th accidentally joins a random photo group on her phone and
chats with the regulars until she has to leave.

Usage:
    .venv/bin/python tools/simulate_group.py
    .venv/bin/python tools/simulate_group.py --json out.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import nonebot
from pydantic import BaseModel, Field, field_validator

from march7th_core.llm import LLMError, close_client, generate_messages
from march7th_core.scenario import (
    BEATS,
    MARCH,
    MAX_MARCH_CHARS,
    MAX_NPC_CHARS,
    build_march_prompt,
    build_npc_prompt,
    check_march_line,
    member_by_name,
    render_transcript,
    sanitize_march_line,
)
from march7th_core.text import clean_reply


class SimConfig(BaseModel):
    march7th_llm_api_key: str = ""
    march7th_llm_base_url: str = "https://api.deepseek.com/v1"
    march7th_llm_model: str = "deepseek-chat"
    march7th_temperature: float = Field(default=0.95, ge=0, le=2)
    march7th_enable_corpus: bool = True
    march7th_system_extra: str = ""

    @field_validator("march7th_llm_base_url")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.rstrip("/")


def _march_messages(system: str, history: list[tuple[str, str]], cue: str) -> list[dict]:
    messages: list[dict] = [{"role": "system", "content": system}]
    for speaker, text in history:
        if speaker == "system":
            continue
        role = "assistant" if speaker == MARCH else "user"
        messages.append({"role": role, "content": f"{speaker}：{text}"})
    messages.append({"role": "user", "content": f"（旁白）{cue}"})
    return messages


def _npc_messages(system: str, history: list[tuple[str, str]], cue: str) -> list[dict]:
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"（旁白）{cue}"},
    ]


def _clean(raw: str, speaker: str, limit: int) -> str:
    line = clean_reply(raw, limit)
    for prefix in (f"{speaker}：", f"{speaker}:", "（旁白）", "旁白："):
        if line.startswith(prefix):
            line = line[len(prefix) :].lstrip()
    return line.strip()


async def _ask_march(config: SimConfig, history: list[tuple[str, str]], cue: str) -> str:
    feedback = ""
    line = ""
    use_corpus = True
    for attempt in range(1, 4):
        system = build_march_prompt(
            history,
            cue,
            feedback=feedback,
            use_corpus=use_corpus,
        )
        messages = _march_messages(system, history, cue)
        try:
            raw = await generate_messages(config, messages, max_tokens=180)
        except LLMError as exc:
            print(f"三月七 生成失败: {exc}")
            return ""
        line = sanitize_march_line(_clean(raw, MARCH, MAX_MARCH_CHARS), history)
        note = check_march_line(line, history)
        if not note:
            return line
        print(f"  [重写 {attempt}] {note}")
        feedback = note
        if "照抄" in note:
            use_corpus = False
    return line


async def run(verbose: bool = True, pace: float = 0.0) -> list[tuple[str, str]]:
    nonebot.init(_env_file=str(ROOT / ".env"))
    config = SimConfig(**nonebot.get_driver().config.model_dump())
    history: list[tuple[str, str]] = []

    try:
        for index, beat in enumerate(BEATS, 1):
            if beat.is_system:
                history.append(("system", beat.cue))
                if verbose:
                    print(f"（{beat.cue}）")
                if pace:
                    await asyncio.sleep(pace)
                continue

            if beat.is_march:
                line = await _ask_march(config, history, beat.cue)
                if not line:
                    continue
                history.append((beat.speaker, line))
                if verbose:
                    print(f"{beat.speaker}：{line}")
                if pace:
                    await asyncio.sleep(pace)
                continue

            member = member_by_name(beat.speaker)
            if member is None:
                continue
            system = build_npc_prompt(member, history, beat.cue)
            messages = _npc_messages(system, history, beat.cue)
            try:
                raw = await generate_messages(config, messages, max_tokens=120)
            except LLMError as exc:
                print(f"[{index}] {beat.speaker} 生成失败: {exc}")
                continue

            line = _clean(raw, beat.speaker, MAX_NPC_CHARS)
            if not line:
                continue
            history.append((beat.speaker, line))
            if verbose:
                print(f"{beat.speaker}：{line}")
            if pace:
                await asyncio.sleep(pace)
    finally:
        await close_client()
    return history


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--pace", type=float, default=0.0)
    args = parser.parse_args()

    history = asyncio.run(run(verbose=not args.quiet, pace=args.pace))
    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    "group": "周末去哪儿拍照",
                    "lines": [
                        {"speaker": speaker, "text": text}
                        for speaker, text in history
                    ],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    if not args.quiet:
        print()
        print(render_transcript(history))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
