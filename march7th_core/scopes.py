from __future__ import annotations

import re
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import Enum

RELATIONSHIP_TIERS: tuple[str, ...] = ("close", "familiar", "known", "stranger")

TIER_RANK: dict[str, int] = {name: index for index, name in enumerate(RELATIONSHIP_TIERS)}

DEFAULT_TIER = "stranger"

PROFILE_TTL_SECONDS = 60 * 60 * 24 * 30
TRANSIENT_TTL_SECONDS = 60 * 30
MAX_TRANSIENT_PER_PEER = 8
MAX_SELF_NOTES = 20
MAX_GROUP_TOPICS = 8
MAX_GROUP_MEMES = 8

_ADDRESS_BOUNDARY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:不要|别|请勿)(?:再)?叫我[\s「“\"]?([^\s，,。！!？?」”\"]{1,12})"),
    re.compile(r"(?:不要|别|请勿)(?:再)?叫(?:我)?[\s「“\"]?([^\s，,。！!？?」”\"]{1,12})(?:就好|就行)"),
    re.compile(r"我(?:不喜欢|讨厌|不想听)(?:被叫|被称呼)[\s「“\"]?([^\s，,。！!？?」”\"]{1,12})"),
)

_ADDRESS_TAIL_PATTERN = re.compile(r"(?:就好|就行|了吧|了|吧|哦|呀)$")

_TOPIC_BOUNDARY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:不要|别|请勿)(?:再)?(?:在群里)?提(?:起)?我(?:的)?[\s「“\"]?([^\s，,。！!？?」”\"]{0,12})"),
    re.compile(r"(?:不要|别|请勿)(?:再)?聊(?:起)?我(?:的)?[\s「“\"]?([^\s，,个,。！!？?」”\"]{0,12})"),
    re.compile(r"我(?:不想|不希望|不喜欢)(?:被)?(?:提|聊)(?:起)?(?:我的)?[\s「“\"]?([^\s，,。！!？?」”\"]{1,12})"),
)

_PREFERENCE_PATTERN = re.compile(
    r"我(?:很|超|特别|最)?(?:喜欢|爱|迷上|想学|想玩)([\u4e00-\u9fa5A-Za-z0-9]{1,16})"
)

_GROUP_DECISION_PATTERN = re.compile(r"(?:大家|我们|群里)(?:今天|以后|之后|统一|都)([^\n。！？!?]{2,40})")

_TEMP_WORD_PATTERN = re.compile(r"(今天|今晚|这会儿|现在|暂时|先)")
_TEMP_DIRECTIVE_PATTERN = re.compile(r"(别|不要|请勿|暂时|先)")


class Scope(str, Enum):
    MEMBER = "member"
    GROUP = "group"
    SELF = "self"
    TRANSIENT = "transient"
    CORPUS = "corpus"


@dataclass
class MemberProfile:
    peer_id: str
    group_id: str
    display_name: str = ""
    relationship_tier: str = DEFAULT_TIER
    allowed_address_terms: list[str] = field(default_factory=list)
    forbidden_address_terms: list[str] = field(default_factory=list)
    interest_tags: list[str] = field(default_factory=list)
    off_limit_topics: list[str] = field(default_factory=list)
    interaction_summary: str = ""
    boundaries: list[str] = field(default_factory=list)
    fact_type: str = "identity"
    confidence: float = 0.5
    expires_at: float | None = None
    sensitivity: str = "normal"

    def expired(self, now: float | None = None) -> bool:
        if self.expires_at is None:
            return False
        return (now if now is not None else time.time()) >= self.expires_at

    def allows_term(self, term: str) -> bool:
        return not any(term and term in blocked for blocked in self.forbidden_address_terms)


@dataclass
class GroupProfile:
    group_id: str
    atmosphere: str = ""
    recent_topics: list[str] = field(default_factory=list)
    memes: list[str] = field(default_factory=list)
    decisions: list[str] = field(default_factory=list)


@dataclass
class TransientEntry:
    content: str
    expires_at: float


@dataclass(frozen=True)
class WriteDecision:
    scope: Scope
    content: str
    ttl: int | None = None
    promote_to_group: bool = False
    reason: str = ""


def normalize_tier(value: str) -> str:
    return value if value in TIER_RANK else DEFAULT_TIER


@dataclass(frozen=True)
class RelatedMemory:
    source_peer: str
    source_label: str
    content: str

    def as_injection(self) -> str:
        label = self.source_label
        if label.startswith("某位群友（") and label.endswith("）"):
            name = label[len("某位群友（") : -1]
            return f"某位群友「{name}」曾提过：{self.content}"
        return f"{label}曾提过：{self.content}"


def _bigrams(text: str) -> set[str]:
    cleaned = re.sub(r"\s+", "", text)
    return {cleaned[i : i + 2] for i in range(len(cleaned) - 1)} if len(cleaned) > 1 else set()


def _tag_matches(tag: str, keywords: list[str], message: str) -> bool:
    if not tag:
        return False
    if message and tag in message:
        return True
    for word in keywords:
        if not word:
            continue
        if word in tag or tag in word:
            return True
    haystack = _bigrams(message) | {gram for word in keywords for gram in _bigrams(word)}
    return bool(haystack & _bigrams(tag))


class ScopeMemory:
    """Member / Group / Self / Transient memory with strict isolation."""

    def __init__(self, max_groups: int = 500, max_members: int = 5000) -> None:
        self._max_groups = max_groups
        self._max_members = max_members
        self._members: OrderedDict[tuple[str, str], MemberProfile] = OrderedDict()
        self._groups: OrderedDict[str, GroupProfile] = OrderedDict()
        self._self: dict[str, list[str]] = {}
        self._transient: dict[tuple[str, str], list[TransientEntry]] = {}

    def _touch(self, mapping: OrderedDict, key, limit: int) -> None:
        mapping.move_to_end(key)
        while len(mapping) > limit:
            mapping.popitem(last=False)

    def ensure_member(
        self,
        group_id: str,
        peer_id: str,
        display_name: str = "",
        tier: str | None = None,
    ) -> MemberProfile:
        key = (group_id, peer_id)
        profile = self._members.get(key)
        if profile is None:
            profile = MemberProfile(peer_id=peer_id, group_id=group_id, relationship_tier=normalize_tier(tier or DEFAULT_TIER))
            self._members[key] = profile
        if display_name:
            profile.display_name = display_name
        if tier:
            profile.relationship_tier = normalize_tier(tier)
        self._touch(self._members, key, self._max_members)
        return profile

    def get_member(self, group_id: str, peer_id: str) -> MemberProfile | None:
        profile = self._members.get((group_id, peer_id))
        if profile is None:
            return None
        if profile.expired():
            self._members.pop((group_id, peer_id), None)
            return None
        return profile

    def group_profile(self, group_id: str) -> GroupProfile:
        profile = self._groups.get(group_id)
        if profile is None:
            profile = GroupProfile(group_id=group_id)
            self._groups[group_id] = profile
        self._touch(self._groups, group_id, self._max_groups)
        return profile

    def add_self_note(self, group_id: str, note: str) -> None:
        notes = self._self.setdefault(group_id, [])
        if note and note not in notes:
            notes.append(note)
            del notes[:-MAX_SELF_NOTES]

    def self_notes(self, group_id: str) -> list[str]:
        return list(self._self.get(group_id, ()))

    def add_transient(self, group_id: str, peer_id: str, content: str, ttl: int = TRANSIENT_TTL_SECONDS) -> None:
        if not content:
            return
        key = (group_id, peer_id)
        entries = self._transient.setdefault(key, [])
        entries.append(TransientEntry(content=content, expires_at=time.time() + ttl))
        del entries[:-MAX_TRANSIENT_PER_PEER]

    def clear_transient(self, group_id: str, peer_id: str) -> None:
        self._transient.pop((group_id, peer_id), None)

    def transients(self, group_id: str, peer_id: str, now: float | None = None) -> list[str]:
        moment = now if now is not None else time.time()
        entries = self._transient.get((group_id, peer_id), [])
        alive = [entry for entry in entries if entry.expires_at > moment]
        self._transient[(group_id, peer_id)] = alive
        return [entry.content for entry in alive]

    def add_group_topic(self, group_id: str, topic: str) -> None:
        profile = self.group_profile(group_id)
        if topic and topic not in profile.recent_topics:
            profile.recent_topics.append(topic)
            del profile.recent_topics[:-MAX_GROUP_TOPICS]

    def add_group_meme(self, group_id: str, meme: str) -> None:
        profile = self.group_profile(group_id)
        if meme and meme not in profile.memes:
            profile.memes.append(meme)
            del profile.memes[:-MAX_GROUP_MEMES]

    def add_group_decision(self, group_id: str, decision: str) -> None:
        profile = self.group_profile(group_id)
        if decision and decision not in profile.decisions:
            profile.decisions.append(decision)

    def describe_peer(self, group_id: str, peer_id: str) -> str:
        profile = self._members.get((group_id, peer_id))
        if profile is None or profile.expired():
            return "某位群友"
        if profile.display_name:
            return f"某位群友（{profile.display_name}）"
        return "某位群友"

    def search_related_peers(
        self,
        group_id: str,
        *,
        exclude: str,
        keywords: list[str],
        message: str = "",
        limit: int = 2,
    ) -> list[RelatedMemory]:
        hits: list[tuple[int, RelatedMemory]] = []
        for (member_group, member_id), profile in self._members.items():
            if member_group != group_id or member_id == exclude:
                continue
            if profile.expired() or not profile.interest_tags:
                continue
            matched = [
                tag for tag in profile.interest_tags if _tag_matches(tag, keywords, message)
            ]
            if not matched:
                continue
            label = self.describe_peer(group_id, member_id)
            content = "喜欢" + "、".join(matched)
            hits.append((len(matched), RelatedMemory(source_peer=member_id, source_label=label, content=content)))
        hits.sort(key=lambda item: item[0], reverse=True)
        return [entry for _, entry in hits[:limit]]


def _extract_address_boundaries(message: str) -> list[str]:
    found: list[str] = []
    for pattern in _ADDRESS_BOUNDARY_PATTERNS:
        for match in pattern.finditer(message):
            term = _ADDRESS_TAIL_PATTERN.sub("", match.group(1).strip())
            if term and term not in found:
                found.append(term)
    return found


def _extract_topic_boundaries(message: str) -> list[str]:
    found: list[str] = []
    for pattern in _TOPIC_BOUNDARY_PATTERNS:
        for match in pattern.finditer(message):
            term = match.group(1).strip("我的，, ")
            if term:
                found.append(term)
    return found


def _extract_preferences(message: str) -> list[str]:
    return [match.group(1).strip() for match in _PREFERENCE_PATTERN.finditer(message) if match.group(1).strip()]


def decide_write(message: str, *, sender_id: str, group_id: str, is_private: bool = False) -> WriteDecision:
    address_terms = _extract_address_boundaries(message)
    if address_terms:
        return WriteDecision(
            scope=Scope.MEMBER,
            content="不要叫：" + "、".join(address_terms),
            reason="address-boundary",
        )
    topic_terms = _extract_topic_boundaries(message)
    if topic_terms:
        return WriteDecision(
            scope=Scope.MEMBER,
            content="别聊：" + "、".join(topic_terms),
            reason="topic-boundary",
        )
    prefs = _extract_preferences(message)
    if prefs:
        return WriteDecision(
            scope=Scope.MEMBER,
            content="喜欢：" + "、".join(prefs),
            reason="preference",
        )
    group_match = _GROUP_DECISION_PATTERN.search(message)
    if group_match:
        content = group_match.group(0).strip()
        if _TEMP_WORD_PATTERN.search(content):
            return WriteDecision(
                scope=Scope.TRANSIENT,
                content=content,
                ttl=TRANSIENT_TTL_SECONDS,
                reason="temporary-group-state",
            )
        return WriteDecision(
            scope=Scope.GROUP,
            content=content,
            promote_to_group=True,
            reason="group-decision",
        )
    if _TEMP_WORD_PATTERN.search(message) and _TEMP_DIRECTIVE_PATTERN.search(message):
        return WriteDecision(
            scope=Scope.TRANSIENT,
            content=message.strip()[:40],
            ttl=TRANSIENT_TTL_SECONDS,
            reason="temporary-state",
        )
    return WriteDecision(scope=Scope.CORPUS, content="", reason="roleplay-or-world-knowledge")


def apply_write(
    store: ScopeMemory,
    decision: WriteDecision,
    *,
    sender_id: str,
    group_id: str,
    display_name: str = "",
) -> None:
    if decision.scope is Scope.CORPUS or not decision.content:
        return
    if decision.scope is Scope.TRANSIENT:
        store.add_transient(group_id, sender_id, decision.content, ttl=decision.ttl or TRANSIENT_TTL_SECONDS)
        return
    if decision.scope is Scope.GROUP:
        store.add_group_meme(group_id, decision.content)
        if decision.promote_to_group:
            store.add_group_decision(group_id, decision.content)
        return
    profile = store.ensure_member(group_id, sender_id, display_name)
    if decision.reason == "address-boundary":
        term = decision.content.removeprefix("不要叫：")
        profile.forbidden_address_terms.extend(term.split("、"))
        profile.boundaries.append(decision.content)
        profile.confidence = 1.0
        profile.sensitivity = "private"
    elif decision.reason == "topic-boundary":
        profile.off_limit_topics.extend(decision.content.removeprefix("别聊：").split("、"))
        profile.boundaries.append(decision.content)
        profile.confidence = 1.0
        profile.sensitivity = "private"
    elif decision.reason == "preference":
        tags = decision.content.removeprefix("喜欢：").split("、")
        for tag in tags:
            if tag and tag not in profile.interest_tags:
                profile.interest_tags.append(tag)
        profile.fact_type = "preference"
        profile.confidence = max(profile.confidence, 0.7)
    profile.interaction_summary = (profile.interaction_summary + " " + decision.content).strip()[-120:]


def build_context(
    store: ScopeMemory,
    *,
    group_id: str,
    sender_id: str,
    message: str,
    keywords: list[str],
    relationship_tier: str | None = None,
) -> dict[str, object]:
    member = store.get_member(group_id, sender_id)
    if member is None:
        member = store.ensure_member(group_id, sender_id, tier=relationship_tier)
    related = store.search_related_peers(
        group_id,
        exclude=sender_id,
        keywords=keywords,
        message=message,
    )
    return {
        "member_scope": {
            "peer_id": member.peer_id,
            "display_name": member.display_name,
            "relationship_tier": member.relationship_tier,
            "interest_tags": list(member.interest_tags),
            "boundaries": list(member.boundaries),
            "forbidden_address_terms": list(member.forbidden_address_terms),
            "off_limit_topics": list(member.off_limit_topics),
            "interaction_summary": member.interaction_summary,
        },
        "group_scope": {
            "recent_topics": list(store.group_profile(group_id).recent_topics),
            "memes": list(store.group_profile(group_id).memes),
            "decisions": list(store.group_profile(group_id).decisions),
        },
        "self_experience": store.self_notes(group_id),
        "transient": store.transients(group_id, sender_id),
        "related_with_source": [entry.as_injection() for entry in related],
        "rules": [
            "禁止把其他 peer 的亲近语气套用到当前 sender",
            "边界信息优先于风格化生成",
            "临时状态不得长期化",
            "群级梗不得写成当前 sender 的个人事实",
        ],
    }


def render_context_block(context: dict[str, object]) -> str:
    member = context["member_scope"]
    group = context["group_scope"]
    tier = member["relationship_tier"]
    lines: list[str] = []

    lines.append(f"当前说话的人：{member['display_name'] or member['peer_id']}（关系：{tier}）")
    if member["interest_tags"]:
        lines.append("TA 提过喜欢：" + "、".join(member["interest_tags"]))
    if member["forbidden_address_terms"]:
        lines.append("不许用这些称呼：" + "、".join(member["forbidden_address_terms"]))
    if member["off_limit_topics"]:
        lines.append("不要主动聊这些话题：" + "、".join(member["off_limit_topics"]))
    if member["boundaries"]:
        lines.append("必须遵守的边界（最高优先级，覆盖任何风格化表达）：" + "；".join(member["boundaries"]))
    if member["interaction_summary"]:
        lines.append("和 TA 的互动摘要：" + member["interaction_summary"])

    group_bits: list[str] = []
    if group["recent_topics"]:
        group_bits.append("最近话题：" + "、".join(group["recent_topics"]))
    if group["memes"]:
        group_bits.append("群内梗：" + "、".join(group["memes"]))
    if group["decisions"]:
        group_bits.append("群级约定：" + "、".join(group["decisions"]))
    if group_bits:
        lines.append("这个群的上下文（属于群，不属于任何人）：" + "；".join(group_bits))

    if context["transient"]:
        lines.append("临时状态（会过期，不要长期化）：" + "；".join(context["transient"]))

    if context["related_with_source"]:
        lines.append("其他群友的公开信息（带来源，不能当成当前说话人说的）：" + "；".join(context["related_with_source"]))

    if context["self_experience"]:
        lines.append("你自己的经验：" + "；".join(context["self_experience"]))

    if tier == "stranger":
        lines.append("这一位是陌生群友：先观察，客气一点，不要用亲近的称呼，不要提她的深层身世。")
    elif tier == "known":
        lines.append("这一位只是认识：轻松但保持距离，可以用短句和问句。")
    elif tier == "familiar":
        lines.append("这一位是常聊的群友：可以吐槽、可以好奇，但不要越界。")
    else:
        lines.append("这一位是亲近的人：可以直球表达关心和依赖，但脆弱的话只在极稀有的时刻说。")

    return "\n".join(f"- {line}" for line in lines)
