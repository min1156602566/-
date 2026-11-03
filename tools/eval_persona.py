"""Compare persona fidelity with and without the corpus layer.

Usage:
    .venv/bin/python tools/eval_persona.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import nonebot
from pydantic import BaseModel, Field, field_validator

from march7th_core.llm import LLMError, close_client, generate_reply
from march7th_core.text import clean_reply

PROMPTS = (
    "你好呀，第一次找你聊天",
    "你还记得自己的过去吗",
    "我今天一个人待着，有点难受",
    "你喜欢拍照吗，为什么",
    "长夜月是谁",
    "丹恒是个什么样的人",
)


class CheckConfig(BaseModel):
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


async def _ask(config: CheckConfig, text: str) -> str:
    try:
        answer = await generate_reply(config, [], text)
    except LLMError as exc:
        return f"[失败] {exc}"
    return clean_reply(answer, 200)


async def main() -> int:
    nonebot.init(_env_file=str(ROOT / ".env"))
    base = CheckConfig(**nonebot.get_driver().config.model_dump())
    on = base.model_copy(update={"march7th_enable_corpus": True})
    off = base.model_copy(update={"march7th_enable_corpus": False})

    try:
        for text in PROMPTS:
            print("=" * 60)
            print(f"用户: {text}")
            print(f"  无语料: {await _ask(off, text)}")
            print(f"  有语料: {await _ask(on, text)}")
    finally:
        await close_client()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
