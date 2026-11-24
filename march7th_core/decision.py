from __future__ import annotations

import random
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from enum import Enum

from .corpus import DAILY_EXAMPLES

NAME_CALLS: tuple[str, ...] = ("三月七", "小三月", "阿七", "三月", "冷面小粉龙")

INTEREST_KEYWORDS: tuple[str, ...] = (
    "拍照",
    "照片",
    "相机",
    "相册",
    "摄影",
    "过去",
    "回忆",
    "星星",
    "星空",
    "果汁",
    "列车",
    "六相冰",
    "丹恒",
    "姬子",
    "瓦尔特",
    "帕姆",
    "开拓者",
)

EMOTION_KEYWORDS: tuple[str, ...] = ("告别", "离开", "一个人", "难过", "伤心", "孤独", "孤单", "失去")

SPEAK_TOPIC_KEYWORDS: tuple[str, ...] = INTEREST_KEYWORDS + ("拍照", "记录")

MAX_PROACTIVE_IN_WINDOW = 3
WINDOW_SIZE = 20

FOLLOW_WINDOW_SECONDS = 180
READ_DELAY_SECONDS = 2.0
CHARS_PER_SECOND = 3.0
MAX_TYPING_DELAY_SECONDS = 12.0

MAX_SINGLE_CHARS = 20
MAX_TOTAL_CHARS = 40
MAX_CHUNKS = 3

_QUESTION_PATTERN = re.compile(r"[?？]|吗|呢|吧")
_SELF_VULNERABLE_PATTERN = re.compile(
    r"(?:我(?:真的|好|很|有点|会)?(?:不想|害怕|怕)[^，。！？~～]{0,6}(?:一个人|孤单|独处))"
    r"|(?:别(?:走|离开|丢下我))"
    r"|(?:不要(?:走|离开我))"
    r"|(?:我(?:不想|不想再)[^，。！？~～]{0,6}一个人)"
)
_BULLET_PATTERN = re.compile(r"(?m)^\s*(?:[-*·•]|\d+[.、)）]|[一二三四五六七八九十]+[、.])\s*")
_STRUCTURE_PATTERN = re.compile(r"首先|其次|再次|最后|总之|综上|总而言之|总的来说|总结一下")
_BLESSING_TAIL = re.compile(r"(祝你|希望你能|愿你|祝您)[^。！？!?]{0,20}[。！!]?$")


class WillLevel(str, Enum):
    SILENT = "silent"
    CONSIDER = "consider"
    PROACTIVE = "proactive"


@dataclass
class SpeakContext:
    is_group: bool = True
    is_at_me: bool = False
    text: str = ""
    recent_message_count: int = 0
    recent_speak_count: int = 0
    seconds_since_last_speak: float | None = None
    recent_bot_spoke: bool = False
    group_quiet: bool = False
    current_sender_tier: str = "stranger"
    history_question_streak: int = 0


@dataclass
class SpeakDecision:
    will: WillLevel
    should_reply: bool
    reason: str
    delay_seconds: float = 0.0
    max_chunks: int = 1
    allow_proactive: bool = True
    notes: list[str] = field(default_factory=list)


def _called_by_name(text: str) -> bool:
    return any(name in text for name in NAME_CALLS)


def _mentions_interest(text: str) -> bool:
    return any(keyword in text for keyword in INTEREST_KEYWORDS)


def _mentions_emotion(text: str) -> bool:
    return any(keyword in text for keyword in EMOTION_KEYWORDS)


def _is_question(text: str) -> bool:
    return text.rstrip().endswith(("？", "?"))


def default_rng() -> random.Random:
    """Seam for deterministic tests of the probabilistic branches."""
    return random.Random()


def typing_delay(
    reply: str,
    elapsed_model_seconds: float = 0.0,
    *,
    read_delay_seconds: float = READ_DELAY_SECONDS,
    chars_per_second: float = CHARS_PER_SECOND,
    max_delay_seconds: float = MAX_TYPING_DELAY_SECONDS,
) -> float:
    rate = chars_per_second if chars_per_second > 0 else CHARS_PER_SECOND
    target = read_delay_seconds + len(reply) / rate
    target = min(target, max_delay_seconds)
    return max(target - max(elapsed_model_seconds, 0.0), 0.0)


def chunk_delay(rng: random.Random | None = None, *, low: float = 0.8, high: float = 2.0) -> float:
    generator = rng or default_rng()
    low, high = min(low, high), max(low, high)
    return generator.uniform(low, high)


def decide_speak(
    ctx: SpeakContext,
    *,
    rng: random.Random | None = None,
    proactive_limit: int = MAX_PROACTIVE_IN_WINDOW,
    follow_window_seconds: float = FOLLOW_WINDOW_SECONDS,
) -> SpeakDecision:
    rng = rng or default_rng()
    text = ctx.text or ""
    interest = _mentions_interest(text)
    emotion = _mentions_emotion(text)
    called = ctx.is_at_me or _called_by_name(text)

    if not ctx.is_group:
        return SpeakDecision(
            will=WillLevel.PROACTIVE,
            should_reply=True,
            reason="private-chat",
            max_chunks=MAX_CHUNKS,
        )

    recent_speak_pressure = proactive_limit > 0 and ctx.recent_speak_count >= proactive_limit
    in_follow_window = (
        ctx.seconds_since_last_speak is not None
        and ctx.seconds_since_last_speak <= follow_window_seconds
    )

    if called:
        chunks = 3 if in_follow_window or ctx.current_sender_tier in {"close", "familiar"} else 1
        return SpeakDecision(
            will=WillLevel.CONSIDER,
            should_reply=True,
            reason="called",
            max_chunks=chunks,
            notes=["被点名了，回应短一点"],
        )

    if emotion:
        if ctx.current_sender_tier in {"close", "familiar"}:
            note = "情绪例外：可以稍微放软一点，一次短而轻的回应就够，别长篇。"
        else:
            note = (
                "情绪例外：可以开口安慰，但对这一位还不熟，"
                "只用一句轻的关心，不要说「一个人」「别走」这类脆弱表达。"
            )
        return SpeakDecision(
            will=WillLevel.PROACTIVE,
            should_reply=True,
            reason="emotion-exception",
            max_chunks=1,
            notes=[note],
        )

    if recent_speak_pressure:
        return SpeakDecision(
            will=WillLevel.SILENT,
            should_reply=False,
            reason="proactive-cooldown",
            allow_proactive=False,
            notes=["最近说得太多了，这一轮只窥屏"],
        )

    if interest and in_follow_window and rng.random() < 0.8:
        return SpeakDecision(
            will=WillLevel.CONSIDER,
            should_reply=True,
            reason="interest-follow",
            max_chunks=1 if ctx.current_sender_tier == "stranger" else 2,
        )

    if ctx.group_quiet and (interest or _is_question(text)) and rng.random() < 0.35:
        return SpeakDecision(
            will=WillLevel.PROACTIVE,
            should_reply=True,
            reason="quiet-group-opening",
            max_chunks=1,
            notes=["群里安静下来了，可以轻轻接一句，不要长篇"],
        )

    return SpeakDecision(
        will=WillLevel.SILENT,
        should_reply=False,
        reason="default-silence",
        notes=["沉默是正当行为"],
    )


@dataclass(frozen=True)
class StyleVerdict:
    ok: bool
    reasons: tuple[str, ...] = ()
    fixed: str = ""

    def feedback(self) -> str:
        return "；".join(self.reasons)


_TONE_MARKS = ("~", "～", "啦", "嘛", "哦", "呀", "呢")


def _tone_density(text: str) -> float:
    if not text:
        return 0.0
    marks = sum(text.count(char) for char in _TONE_MARKS)
    return marks / max(len(text), 1)


def corpus_tone_density() -> float:
    """Measured tone-particle density of March 7th's own daily lines."""
    samples = [example.text for example in DAILY_EXAMPLES]
    if not samples:
        return 0.0
    total_marks = sum(sum(text.count(char) for char in _TONE_MARKS) for text in samples)
    total_chars = sum(len(text) for text in samples)
    return total_marks / max(total_chars, 1)


def _has_question(text: str) -> bool:
    return bool(_QUESTION_PATTERN.search(text))


def _has_ellipsis(text: str) -> bool:
    return "…" in text or "..." in text or "。。。" in text


def _normalize_for_compare(text: str) -> str:
    stripped = "".join(ch for ch in text if ch not in "，。！？~～、,.!? \u3000\u2026")
    return stripped


def _is_near_duplicate(text: str, previous: list[str], threshold: float = 0.95) -> bool:
    current = _normalize_for_compare(text)
    if len(current) < 3:
        return False
    for line in previous:
        other = _normalize_for_compare(line)
        if not other:
            continue
        if current == other:
            return True
        if abs(len(current) - len(other)) > max(len(current), len(other)) // 2:
            continue
        if SequenceMatcher(None, current, other).ratio() >= threshold:
            return True
    return False


def validate_reply(
    reply: str,
    *,
    relationship_tier: str = "stranger",
    question_streak: int = 0,
    bravado: bool = False,
    serious: bool = False,
    recent_replies: list[str] | None = None,
    max_single_chars: int = MAX_SINGLE_CHARS,
    max_total_chars: int = MAX_TOTAL_CHARS,
) -> StyleVerdict:
    text = reply.strip()
    reasons: list[str] = []

    if not text:
        return StyleVerdict(ok=False, reasons=("空回复，重写",))

    if len(text) > max_total_chars:
        reasons.append(
            f"太长了（{len(text)} 字），整段压到 {max_total_chars} 字以内，或拆成更短的句子"
        )

    if not reasons and len(text) > max_single_chars:
        chunks = split_chunks(text, max_chunks=MAX_CHUNKS, limit=max_single_chars)
        if not chunks or any(len(chunk) > max_single_chars for chunk in chunks):
            reasons.append(f"单句超过 {max_single_chars} 字，需要拆开")

    if _BULLET_PATTERN.search(text):
        reasons.append("出现了分点或序号，群聊里不要这样")

    if _STRUCTURE_PATTERN.search(text):
        reasons.append("出现了「首先/其次/总之」这类结构化词")

    if _BLESSING_TAIL.search(text):
        reasons.append("结尾像客服祝福，删掉")

    baseline = corpus_tone_density()
    vulnerable = bool(_SELF_VULNERABLE_PATTERN.search(text)) or _has_ellipsis(text)
    if (
        relationship_tier in {"close", "familiar"}
        and baseline > 0
        and not vulnerable
        and _tone_density(text) < baseline * 0.35
    ):
        reasons.append("语气词比平时少太多了，补一个「啦」「嘛」或波浪号")

    if text.count("~") + text.count("～") > 2:
        reasons.append("波浪号太多，收一收")

    if bravado and not any(word in text for word in ("本姑娘", "怎么可能", "出马")):
        reasons.append("逞强的场合要用「本姑娘」的语气")

    if serious and text.startswith("咱"):
        reasons.append("认真说感受时用「我」")

    if question_streak >= 1 and _has_question(text):
        reasons.append("上一条已经在追问了，这条别再问")

    if relationship_tier == "stranger" and _SELF_VULNERABLE_PATTERN.search(text):
        reasons.append("对陌生群友不要说这种自我暴露的脆弱话，换成一句轻的关心")

    if recent_replies and _is_near_duplicate(text, recent_replies):
        reasons.append("这句和刚才说过的太像了，换个说法")

    return StyleVerdict(ok=not reasons, reasons=tuple(reasons), fixed=_soft_fix(text))


def _soft_fix(text: str) -> str:
    fixed = _BLESSING_TAIL.sub("", text).strip()
    if len(fixed) > MAX_TOTAL_CHARS:
        fixed = fixed[: MAX_TOTAL_CHARS - 1].rstrip() + "…"
    return fixed


def fit_reply(reply: str, max_chars: int = MAX_TOTAL_CHARS) -> str:
    text = reply.strip()
    if len(text) <= max_chars:
        return text
    cut = text[: max_chars - 1]
    boundary = max(cut.rfind(char) for char in ("。", "！", "？", "…", "~", "～"))
    if boundary >= max_chars * 0.5:
        head = cut[: boundary + 1].rstrip().rstrip("。！？!?，,、；;")
        if not head:
            head = cut.rstrip()
        return head[: max_chars - 1].rstrip() + "…"
    return cut.rstrip() + "…"


def split_chunks(reply: str, max_chunks: int = MAX_CHUNKS, limit: int = MAX_SINGLE_CHARS) -> list[str]:
    text = fit_reply(reply)
    if len(text) <= limit or max_chunks <= 1:
        return [text] if text else []

    needed = min(max_chunks, -(-len(text) // limit))
    chunks: list[str] = []
    rest = text

    while rest and len(chunks) < needed:
        slots_left = needed - len(chunks)
        if slots_left == 1:
            chunks.append(rest.strip())
            rest = ""
            break

        budget = len(rest) - (slots_left - 1) * limit
        preferred = -(-len(rest) // slots_left)
        take = min(limit, max(preferred, budget, 1))

        if len(rest) <= take:
            chunks.append(rest.strip())
            rest = ""
            break

        window = rest[:take]
        boundary = max(window.rfind(char) for char in ("。", "！", "？", "…", "~", "～"))
        if boundary < take // 2:
            boundary = max(window.rfind(char) for char in ("，", "、", ",", " "))
        if boundary < take // 2:
            boundary = take - 1
        remainder = rest[boundary + 1 :].strip()
        if len(remainder) > limit * (slots_left - 1):
            boundary = take - 1
            remainder = rest[boundary + 1 :].strip()

        chunks.append(rest[: boundary + 1].strip())
        rest = remainder

    if rest:
        chunks.append(rest)

    return [chunk for chunk in chunks if chunk][:max_chunks]
