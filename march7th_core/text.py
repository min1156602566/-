from __future__ import annotations

import re

from nonebot.adapters.onebot.v11 import Message

_CQ_PATTERN = re.compile(r"\[CQ:[^\]]+\]")
_MARKDOWN_PATTERN = re.compile(r"[*_`#>]+")
_FENCE_PATTERN = re.compile(r"```.*?(?:```|$)", re.DOTALL)
_SPACE_PATTERN = re.compile(r"[ \t\u3000]+")
_EMPTY_LINES_PATTERN = re.compile(r"\n{3,}")
_SENTENCE_END = ("。", "！", "？", "…", "~", "～", "!", "?", ".")
_CODE_LINE_PATTERN = re.compile(r"(?m)^\s{4,}\S.*$")
_SPEAKER_PREFIX_CJK = re.compile(r"^[A-Za-z0-9_·]*[\u4e00-\u9fa5][\u4e00-\u9fa5A-Za-z0-9_·]{0,15}[:：]\s*")
_SPEAKER_PREFIX_ASCII = re.compile(r"^[A-Za-z][A-Za-z0-9_·]{1,15}[:：]\s*(?=[\u4e00-\u9fa5])")
_NOT_A_NAME_PREFIXES = (
    "提醒",
    "告诉",
    "跟你",
    "和你",
    "问你",
    "对了",
    "注意",
    "记得",
    "顺便",
    "其实",
    "然后",
    "不过",
    "所以",
    "因为",
    "如果",
    "要不",
    "就是说",
    "意思是",
)
_KNOWN_SPEAKER_NAMES = ("三月七", "小三月", "阿七", "三月", "冷面小粉龙", "小粉龙")
_EMOJI_PATTERN = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F000-\U0001F2FF"
    "\U0000FE0F"
    "]+"
)


def extract_text(message: Message) -> str:
    parts: list[str] = []
    for segment in message:
        if segment.type == "text":
            parts.append(str(segment.data.get("text", "")))
        elif segment.type == "image":
            parts.append("[图片]")
    return "".join(parts).strip()


def strip_cq(text: str) -> str:
    return _CQ_PATTERN.sub("", text)


def sanitize_input(text: str, max_chars: int) -> str:
    cleaned = strip_cq(text)
    cleaned = _SPACE_PATTERN.sub(" ", cleaned)
    cleaned = _EMPTY_LINES_PATTERN.sub("\n", cleaned).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip() + "…"
    return cleaned


def strip_speaker_prefix(text: str, names: tuple[str, ...] = ()) -> str:
    """Remove a leading "someone:" label the model sometimes copies from chat logs."""
    cleaned = text.lstrip()
    ordered = tuple(dict.fromkeys(tuple(names) + _KNOWN_SPEAKER_NAMES))
    for name in ordered:
        if not name:
            continue
        for sep in (":", "："):
            prefix = name + sep
            if cleaned.startswith(prefix):
                return cleaned[len(prefix) :].lstrip()
    match = _SPEAKER_PREFIX_CJK.match(cleaned)
    if match and len(cleaned) > match.end() and not cleaned.startswith(_NOT_A_NAME_PREFIXES):
        return cleaned[match.end() :].lstrip()
    match = _SPEAKER_PREFIX_ASCII.match(cleaned)
    if match and len(cleaned) > match.end():
        return cleaned[match.end() :].lstrip()
    return cleaned


def clean_reply(text: str, max_chars: int, *, speaker_names: tuple[str, ...] = ()) -> str:
    cleaned = strip_cq(text)
    cleaned = _FENCE_PATTERN.sub("", cleaned)
    cleaned = _CODE_LINE_PATTERN.sub("", cleaned)
    cleaned = _MARKDOWN_PATTERN.sub("", cleaned)
    cleaned = cleaned.replace("\r", "")
    cleaned = _SPACE_PATTERN.sub(" ", cleaned)
    cleaned = _EMPTY_LINES_PATTERN.sub("\n", cleaned).strip()
    cleaned = strip_speaker_prefix(cleaned, speaker_names)
    cleaned = _EMOJI_PATTERN.sub("", cleaned)
    cleaned = _SPACE_PATTERN.sub(" ", cleaned)
    cleaned = cleaned.strip('"“”')
    cleaned = re.sub(r"\n+", " ", cleaned).strip()
    if len(cleaned) > max_chars:
        cut = cleaned[:max_chars]
        boundary = max(cut.rfind(char) for char in _SENTENCE_END)
        if boundary >= max_chars * 0.6:
            cut = cut[: boundary + 1]
        cleaned = cut.rstrip() + "…"
    return cleaned


def split_reply(text: str, limit: int, max_chunks: int = 3) -> list[str]:
    from .decision import split_chunks

    return split_chunks(text, max_chunks=max_chunks, limit=limit)
