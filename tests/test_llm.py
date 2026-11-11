from __future__ import annotations

import asyncio

import httpx
import pytest

from march7th_core import llm
from march7th_core.config import Config
from march7th_core.llm import LLMError, generate_reply


@pytest.fixture(autouse=True)
def _reset_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "_client", None)
    monkeypatch.setattr(llm, "MAX_ATTEMPTS", 2)
    yield
    client = llm._client
    if client is not None and not client.is_closed:
        asyncio.run(client.aclose())
    llm._client = None


def _mock_transport(handler):
    return httpx.MockTransport(handler)


def test_generate_reply_requires_api_key() -> None:
    config = Config(march7th_llm_api_key="")
    with pytest.raises(LLMError):
        asyncio.run(generate_reply(config, [], "你好"))


def test_generate_reply_success(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"choices": [{"message": {"content": "哇，新人好呀！"}}]})

    async def fake_client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=_mock_transport(handler))

    monkeypatch.setattr(llm, "_get_client", fake_client)
    config = Config(march7th_llm_api_key="secret-key", march7th_llm_base_url="https://example.com/v1")
    reply = asyncio.run(generate_reply(config, [], "你好"))

    assert reply == "哇，新人好呀！"
    assert seen["url"] == "https://example.com/v1/chat/completions"
    assert seen["auth"] == "Bearer secret-key"


def test_generate_reply_retries_then_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(500, text="boom")

    async def fake_client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=_mock_transport(handler))

    async def no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr(llm, "_get_client", fake_client)
    monkeypatch.setattr(llm.asyncio, "sleep", no_sleep)
    config = Config(march7th_llm_api_key="k")

    with pytest.raises(LLMError):
        asyncio.run(generate_reply(config, [], "你好"))
    assert calls["count"] == 2


def test_generate_reply_does_not_retry_on_4xx(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(401, text="unauthorized")

    async def fake_client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=_mock_transport(handler))

    async def no_sleep(_: float) -> None:
        return None

    monkeypatch.setattr(llm, "_get_client", fake_client)
    monkeypatch.setattr(llm.asyncio, "sleep", no_sleep)
    config = Config(march7th_llm_api_key="bad")

    with pytest.raises(LLMError):
        asyncio.run(generate_reply(config, [], "你好"))
    assert calls["count"] == 1


def test_payload_labels_group_history_with_speakers() -> None:
    from march7th_core.llm import _payload

    config = Config(march7th_llm_model="m")
    payload = _payload(
        config,
        [("user", "在吗"), ("assistant", "在呀~"), ("user", "拍了张照")],
        "发你看看",
        group=True,
        speaker="小开拓者",
        history_speakers=["阿黎", "", "橘猫"],
    )
    contents = [message["content"] for message in payload["messages"]]
    assert "阿黎：在吗" in contents
    assert "在呀~" in contents
    assert "橘猫：拍了张照" in contents
    assert contents[-1] == "小开拓者：发你看看"


def test_payload_omits_speaker_labels_for_private_chat() -> None:
    from march7th_core.llm import _payload

    config = Config(march7th_llm_model="m")
    payload = _payload(
        config,
        [("user", "在吗")],
        "发你看看",
        group=False,
        speaker="开拓者",
        history_speakers=["开拓者"],
    )
    contents = [message["content"] for message in payload["messages"]]
    assert "在吗" in contents
    assert contents[-1] == "发你看看"
