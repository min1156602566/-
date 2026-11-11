from __future__ import annotations

from .corpus import (
    DAILY_EXAMPLES,
    EMOTION_KEYWORDS,
    KNOWLEDGE_ENTRIES,
    MEMORY_PROGRESSION,
    NIGHT_EXAMPLES,
    NIGHT_KEYWORDS,
    STATUS_EXAMPLES,
    STYLE_ANCHORS,
    Example,
    Knowledge,
)

MAX_CORPUS_CHARS = 1100
MAX_KNOWLEDGE_CHARS = 280


def _excerpt(content: str, limit: int = MAX_KNOWLEDGE_CHARS) -> str:
    if len(content) <= limit:
        return content
    cut = content[:limit]
    boundary = max(cut.rfind(char) for char in ("。", "！", "？", "…"))
    if boundary >= limit * 0.5:
        cut = cut[: boundary + 1]
    return cut.rstrip()

CHARACTER_NAMES: tuple[str, ...] = (
    "丹恒",
    "姬子",
    "瓦尔特",
    "杨叔",
    "帕姆",
    "彦卿",
    "云璃",
    "星期日",
    "开拓者",
)


def _character_of(example: Example) -> str:
    for name in CHARACTER_NAMES:
        if name in example.scene:
            return name
    return ""


def _score(text: str, tags: tuple[str, ...]) -> int:
    return sum(1 for tag in tags if tag and tag in text)


def _pick(pool: tuple[Example, ...], text: str, limit: int) -> list[Example]:
    scored: list[tuple[int, int, Example]] = []
    for order, example in enumerate(pool):
        character = _character_of(example)
        if character and character not in text:
            continue
        score = _score(text, example.tags)
        if score > 0:
            scored.append((score, -order, example))
    scored.sort(reverse=True)
    picked: list[Example] = []
    seen: set[str] = set()
    for _, _, example in scored:
        if example.text in seen:
            continue
        seen.add(example.text)
        picked.append(example)
        if len(picked) >= limit:
            break
    return picked


def _fallback_examples(limit: int) -> list[Example]:
    wanted = {"初次见面", "问候", "道别"}
    picked = [example for example in DAILY_EXAMPLES if example.scene in wanted]
    return picked[:limit]


def select_daily_examples(text: str, limit: int = 3, fallback: bool = True) -> list[Example]:
    picked = _pick(DAILY_EXAMPLES, text, limit)
    if fallback and len(picked) < limit:
        for example in _fallback_examples(limit):
            if example.text not in {item.text for item in picked}:
                picked.append(example)
            if len(picked) >= limit:
                break
    return picked[:limit]


def select_status_examples(text: str, limit: int = 1) -> list[Example]:
    if not any(keyword in text for keyword in EMOTION_KEYWORDS):
        return []
    return _pick(STATUS_EXAMPLES, text, limit)


def select_night_examples(text: str, limit: int = 2) -> list[Example]:
    if not any(keyword in text for keyword in NIGHT_KEYWORDS):
        return []
    picked = _pick(NIGHT_EXAMPLES, text, limit)
    if not picked:
        picked = list(NIGHT_EXAMPLES[:limit])
    return picked


def select_knowledge(text: str, limit: int = 2) -> list[Knowledge]:
    scored: list[tuple[int, int, Knowledge]] = []
    for order, entry in enumerate(KNOWLEDGE_ENTRIES):
        score = _score(text, entry.tags)
        if score > 0:
            scored.append((score, -order, entry))
    scored.sort(reverse=True)
    return [entry for _, _, entry in scored[:limit]]


def is_night_mode(text: str) -> bool:
    return any(keyword in text for keyword in NIGHT_KEYWORDS)


def progression_line(turn_count: int) -> str:
    if turn_count <= 0:
        return ""
    index = min(turn_count // 6, len(MEMORY_PROGRESSION) - 1)
    return MEMORY_PROGRESSION[index]


def build_corpus_block(text: str, turn_count: int = 0) -> str:
    parts: list[str] = []

    night = select_night_examples(text)
    if night:
        lines = "\n".join(f"- {example.text}" for example in night)
        parts.append("【长夜月模式·冷静低沉，说完记得切回来】\n" + lines)
        knowledge = select_knowledge(text)
        if knowledge:
            lines = "\n\n".join(
                f"· {entry.title}\n{_excerpt(entry.content)}" for entry in knowledge
            )
            parts.append("【相关设定·用自己的话讲，别整段背诵】\n" + lines)
        block = "\n\n".join(parts)
        return _clip(block)

    daily = select_daily_examples(text, fallback=False)
    status = select_status_examples(text)
    knowledge = select_knowledge(text)
    hint = progression_line(turn_count)

    if not daily:
        anchors = "\n".join(f"- {example.text}" for example in STYLE_ANCHORS)
        parts.append("【语气参考·照着这个调子说，别照抄】\n" + anchors)
    else:
        lines = "\n".join(f"- {example.text}" for example in daily)
        parts.append("【语气参考·照着这个调子说，别照抄】\n" + lines)

    if status:
        lines = "\n".join(f"- {example.text}" for example in status)
        parts.append("【情绪时刻·放轻一点，别硬撑】\n" + lines)

    if knowledge:
        lines = "\n\n".join(
            f"· {entry.title}\n{_excerpt(entry.content)}" for entry in knowledge
        )
        parts.append("【相关设定·用自己的话讲，别整段背诵】\n" + lines)

    if hint:
        parts.append(f"【记忆观提示·可以自然带一句】\n{hint}")

    return _clip("\n\n".join(parts))


def _clip(block: str) -> str:
    if len(block) <= MAX_CORPUS_CHARS:
        return block
    cut = block[:MAX_CORPUS_CHARS]
    boundary = max(cut.rfind(char) for char in ("。", "！", "？", "…"))
    if boundary >= MAX_CORPUS_CHARS * 0.6:
        cut = cut[: boundary + 1]
    return cut.rstrip()
