from __future__ import annotations

import pytest

from march7th_core.config import Config
from march7th_core.llm import LLMError, _extract_content, _payload
from march7th_core.persona import build_system_prompt
from march7th_core.text import clean_reply, sanitize_input, split_reply


def test_extract_content_plain_text() -> None:
    data = {"choices": [{"message": {"content": "嘿嘿，你好呀"}}]}
    assert _extract_content(data) == "嘿嘿，你好呀"


def test_extract_content_segmented_text() -> None:
    data = {"choices": [{"message": {"content": [{"text": "三月七"}, {"text": "来啦"}]}}]}
    assert _extract_content(data) == "三月七来啦"


def test_extract_content_rejects_empty() -> None:
    with pytest.raises(LLMError):
        _extract_content({"choices": []})
    with pytest.raises(LLMError):
        _extract_content({"choices": [{"message": {"content": "   "}}]})


def test_payload_keeps_history_order() -> None:
    config = Config(march7th_llm_model="test-model", march7th_temperature=0.5)
    payload = _payload(config, [("user", "早上好"), ("assistant", "早呀")], "今天玩什么")
    roles = [message["role"] for message in payload["messages"]]
    assert roles == ["system", "user", "assistant", "user"]
    assert payload["messages"][-1]["content"] == "今天玩什么"
    assert payload["model"] == "test-model"
    assert payload["temperature"] == 0.5


def test_system_prompt_includes_extra() -> None:
    prompt = build_system_prompt("不要提到相机")
    assert "三月七" in prompt
    assert "不要提到相机" in prompt


def test_clean_reply_removes_markdown_and_prefix() -> None:
    raw = "三月七：**嘿嘿**，今天也要开心呀！"
    assert clean_reply(raw, 300) == "嘿嘿，今天也要开心呀！"


def test_clean_reply_truncates_at_sentence_boundary() -> None:
    raw = "第一句话说完了。第二句话也说完了。第三句话还没有说完但是已经很长了" * 3
    result = clean_reply(raw, 40)
    assert len(result) <= 41
    assert result.endswith(("…", "。", "！", "？"))


def test_clean_reply_strips_code_blocks() -> None:
    raw = "嘿嘿，排序很简单！\n\n```python\nnumbers.sort()\nprint(numbers)\n```\n试试看吧～"
    result = clean_reply(raw, 300)
    assert "```" not in result
    assert "numbers.sort" not in result
    assert "嘿嘿" in result
    assert "试试看吧" in result
    assert "\n" not in result


def test_sanitize_input_strips_cq_and_limits() -> None:
    raw = "[CQ:face,id=1]  你好   呀 " + "长" * 50
    result = sanitize_input(raw, 20)
    assert "[CQ:" not in result
    assert len(result) <= 21


def test_split_reply_respects_limit() -> None:
    text = "你好呀。" * 60
    chunks = split_reply(text, 40)
    assert len(chunks) <= 3
    assert all(len(chunk) <= 40 for chunk in chunks)
    assert chunks[-1].endswith("…") or len("".join(chunks)) == len(text)


def test_split_reply_keeps_short_text_intact() -> None:
    assert split_reply("嘿嘿，我来啦！", 40) == ["嘿嘿，我来啦！"]


def test_clean_reply_strips_emoji() -> None:
    raw = "嘿嘿，今天也很开心呀😊🎉"
    assert clean_reply(raw, 300) == "嘿嘿，今天也很开心呀"


def test_system_prompt_always_has_brevity_reminder() -> None:
    prompt = build_system_prompt()
    assert "80 字以内" in prompt
