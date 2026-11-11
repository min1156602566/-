from __future__ import annotations

import asyncio

import httpx
from nonebot.log import logger

from .config import Config
from .corpus_selector import build_corpus_block, is_night_mode
from .persona import build_system_prompt

REQUEST_TIMEOUT = 45.0
MAX_ATTEMPTS = 2


class LLMError(RuntimeError):
    pass


class FatalLLMError(LLMError):
    """Errors that must not be retried, such as auth failures or bad requests."""


_client: httpx.AsyncClient | None = None
_client_lock = asyncio.Lock()


async def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        async with _client_lock:
            if _client is None or _client.is_closed:
                _client = httpx.AsyncClient(
                    timeout=httpx.Timeout(REQUEST_TIMEOUT, connect=10.0),
                    limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
                )
    return _client


async def close_client() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None


def _payload(
    config: Config,
    history: list[tuple[str, str]],
    user_text: str,
    *,
    context_block: str = "",
    group: bool = False,
    speaker: str = "",
    history_speakers: list[str] | None = None,
    temperature: float | None = None,
    max_tokens: int = 256,
) -> dict:
    turn_count = sum(1 for role, _ in history if role == "user")
    corpus_block = ""
    if config.march7th_enable_corpus:
        corpus_block = build_corpus_block(user_text, turn_count)
    night_mode = config.march7th_enable_corpus and is_night_mode(user_text)
    system_prompt = build_system_prompt(
        config.march7th_system_extra,
        corpus_block=corpus_block,
        night_mode=night_mode,
        context_block=context_block,
        group=group,
    )
    messages = [{"role": "system", "content": system_prompt}]
    for index, (role, content) in enumerate(history):
        name = ""
        if history_speakers and index < len(history_speakers):
            name = history_speakers[index]
        if group and name and role == "user":
            messages.append({"role": role, "content": f"{name}：{content}"})
        else:
            messages.append({"role": role, "content": content})
    final = f"{speaker}：{user_text}" if group and speaker else user_text
    messages.append({"role": "user", "content": final})
    return {
        "model": config.march7th_llm_model,
        "messages": messages,
        "temperature": config.march7th_temperature if temperature is None else temperature,
        "max_tokens": max_tokens,
    }


def _extract_content(data: object) -> str:
    if not isinstance(data, dict):
        raise LLMError("unexpected response type")
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise LLMError("empty choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        raise LLMError("missing message")
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        )
    if not isinstance(content, str) or not content.strip():
        raise LLMError("empty content")
    return content.strip()


async def _chat_completion(config: Config, payload: dict) -> str:
    if not config.march7th_llm_api_key:
        raise LLMError("missing api key")

    url = f"{config.march7th_llm_base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {config.march7th_llm_api_key}",
        "Content-Type": "application/json",
    }

    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            client = await _get_client()
            response = await client.post(url, headers=headers, json=payload)
            if response.status_code == 429 or response.status_code >= 500:
                error = LLMError(f"upstream {response.status_code}")
            elif response.status_code >= 400:
                logger.warning(
                    "march7th llm request failed: status={} body={}",
                    response.status_code,
                    response.text[:200],
                )
                raise FatalLLMError(f"upstream {response.status_code}")
            else:
                return _extract_content(response.json())
            raise error
        except FatalLLMError:
            raise
        except (httpx.HTTPError, ValueError, LLMError) as exc:
            last_error = exc
            logger.warning("march7th llm attempt {} failed: {}", attempt, type(exc).__name__)
            if attempt < MAX_ATTEMPTS:
                await asyncio.sleep(0.6 * attempt)
    raise LLMError(str(last_error) if last_error else "unknown error")


async def generate_reply(
    config: Config,
    history: list[tuple[str, str]],
    user_text: str,
    *,
    context_block: str = "",
    group: bool = False,
    speaker: str = "",
    history_speakers: list[str] | None = None,
    temperature: float | None = None,
) -> str:
    payload = _payload(
        config,
        history,
        user_text,
        context_block=context_block,
        group=group,
        speaker=speaker,
        history_speakers=history_speakers,
        temperature=temperature,
    )
    return await _chat_completion(config, payload)


def build_messages_payload(
    config: Config,
    messages: list[dict],
    *,
    temperature: float | None = None,
    max_tokens: int = 256,
) -> dict:
    return {
        "model": config.march7th_llm_model,
        "messages": messages,
        "temperature": config.march7th_temperature if temperature is None else temperature,
        "max_tokens": max_tokens,
    }


async def generate_messages(
    config: Config,
    messages: list[dict],
    *,
    temperature: float | None = None,
    max_tokens: int = 256,
) -> str:
    payload = build_messages_payload(
        config,
        messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    return await _chat_completion(config, payload)
