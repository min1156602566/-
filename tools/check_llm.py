"""Minimal CLI to verify LLM settings without connecting to QQ.

Usage:
    .venv/bin/python tools/check_llm.py "你好呀"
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


async def main() -> int:
    nonebot.init(_env_file=str(ROOT / ".env"))
    config = CheckConfig(**nonebot.get_driver().config.model_dump())
    text = sys.argv[1] if len(sys.argv) > 1 else "简单介绍一下你自己吧"
    try:
        answer = await generate_reply(config, [], text)
    except LLMError as exc:
        print(f"调用失败: {exc}")
        return 1
    else:
        print(clean_reply(answer, 300))
        return 0
    finally:
        await close_client()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
