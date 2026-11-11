from __future__ import annotations

import re
from dataclasses import dataclass

from .corpus_selector import build_corpus_block
from .persona import GROUP_RULES as PERSONA_GROUP_RULES
from .persona import PERSONA

GROUP_NAME = "周末去哪儿拍照"
GROUP_PREMISE = (
    "三月七在手机上想扫一个摄影交流群的二维码，手滑点进了另一个同名头像的群。"
    "她一开始没注意到进错了，直到看见大家聊的内容和自己想的不一样。"
)

MARCH = "三月七"

MAX_MARCH_CHARS = 60
MAX_NPC_CHARS = 40


@dataclass(frozen=True)
class Member:
    name: str
    role: str
    persona: str


@dataclass(frozen=True)
class Beat:
    speaker: str
    cue: str

    @property
    def is_system(self) -> bool:
        return self.speaker == "system"

    @property
    def is_march(self) -> bool:
        return self.speaker == MARCH


MEMBERS: tuple[Member, ...] = (
    Member(
        "阿黎",
        "群管理",
        "说话客气但有点警惕，遇到陌生新人会先问来路，句子短，常用「请问」。",
    ),
    Member(
        "橘猫不加糖",
        "活跃群员",
        "爱玩梗爱起哄，句子很短很跳，喜欢反问，偶尔用「哈哈哈」。",
    ),
    Member(
        "半糖去冰",
        "摄影爱好者",
        "一聊到相机和镜头就停不下来，喜欢追问参数和焦段，语气认真。",
    ),
    Member(
        "老周",
        "潜水老群员",
        "平时很少说话，冒一句就带点冷幽默，句尾常是省略号，不解释自己。",
    ),
)


BEATS: tuple[Beat, ...] = (
    Beat("阿黎", "群里正在商量周末去哪儿拍外景，你顺手问一句大家打算带什么设备。"),
    Beat("system", "三月七 通过扫描二维码加入了群聊"),
    Beat("橘猫不加糖", "你看见有新成员进来，随口问一句这是谁拉进来的，语气随意。"),
    Beat(
        MARCH,
        "你刚扫码进群，看到有人问你是谁，热情打招呼，说自己是被邀请来交流拍照的。",
    ),
    Beat("阿黎", "你觉得有点奇怪，客气地问一下对方是从哪里看到群二维码的。"),
    Beat(
        MARCH,
        "你翻了下手机，发现扫的二维码和群名对不上，意识到进错群了，有点尴尬地说明情况。",
    ),
    Beat("半糖去冰", "你听到「拍照」来了兴趣，先不管对方是不是走错，问一句用什么相机。"),
    Beat(MARCH, "你被问到相机，立刻来劲，简单介绍自己随身带的相机。"),
    Beat("老周", "你冷不丁冒一句，感叹现在还有人认真带相机出门……"),
    Beat(
        MARCH,
        "你接住这句冷幽默，顺着聊两句，说自己拍照是为了记住东西，语气认真一点点。",
    ),
    Beat("橘猫不加糖", "你起哄让新人留下，说走错也是缘分，表达个欢迎。"),
    Beat(MARCH, "你被热情留住，开心地答应先待一会儿，顺便问大家在拍什么主题。"),
    Beat("阿黎", "你作为管理正式欢迎一下，并提醒群规里不让发广告。"),
    Beat(
        MARCH,
        "你答应不会发广告，说自己就是来学拍照的，然后自然地跟大家道别，说要去赶车了。",
    ),
    Beat("半糖去冰", "你有点舍不得，让新人下次拍完记得发图。"),
    Beat(MARCH, "你答应下次带上照片回来，用一句轻快的话收尾。"),
)


def member_by_name(name: str) -> Member | None:
    for member in MEMBERS:
        if member.name == name:
            return member
    return None


def member_list_text() -> str:
    return "、".join(f"{member.name}（{member.role}）" for member in MEMBERS) + f"、{MARCH}"


def transcript_text(history: list[tuple[str, str]]) -> str:
    if not history:
        return "（群里还没有人说话）"
    lines: list[str] = []
    for speaker, text in history:
        if speaker == "system":
            lines.append(f"（{text}）")
        else:
            lines.append(f"{speaker}：{text}")
    return "\n".join(lines)


SCENE_RULES = f"""\
【群聊场景】
你此刻正在手机 QQ 的一个群里，用手机打字。
- 这是个普通网友群，成员互相不熟，说话都短，节奏快。
- 你看不到对方的表情和语气，只能靠文字判断。
- 每次只说一句，最多两句，不超过 {MAX_MARCH_CHARS} 个字。
- 不要提「AI」「模型」「扮演」「人设」这些词，你就是在群里聊天的人。
- 不要每句都带「嘿嘿」「啦」，四轮里最多出现一次。
- 不要主动解释星穹列车、冰、六相冰这些设定；被问起时用一句话带过就好。

【必须守住的三个事实】
- 你是自己在手机上扫二维码进群的，没有人邀请你，也不要说「谁拉我进来的」。
- 你不认识群里任何人，第一次见这些昵称。
- 你原本要加的是摄影交流群，扫错了才进到这里。
"""


def build_march_prompt(
    history: list[tuple[str, str]],
    cue: str,
    feedback: str = "",
    use_corpus: bool = False,
) -> str:
    hint = build_corpus_block(cue, turn_count=len(history)) if use_corpus else ""
    used = sum(
        text.count("嘿嘿")
        for speaker, text in history
        if speaker == MARCH
    )
    style_note = (
        "这一句不要出现「嘿嘿」。"
        if used >= 1
        else "整段对话里「嘿嘿」只能出现一次，这一句先别用。"
    )
    parts = [
        PERSONA,
        PERSONA_GROUP_RULES,
        SCENE_RULES,
        (
            "【群信息】\n"
            f"群名：{GROUP_NAME}\n成员：{member_list_text()}\n"
            "你刚进群，和大家都不认识。你原本想加的是摄影交流群。"
        ),
        "【聊天记录】\n" + transcript_text(history),
        f"【这一轮你要做的事】\n{cue}\n{style_note}",
    ]
    if hint:
        parts.append("【可参考的语料】\n" + hint)
    if feedback:
        parts.append("【上一版不合格，必须改】\n" + feedback)
    parts.append("只输出你要发的那一句话本身，不要带昵称前缀，不要加引号，不要旁白。")
    return "\n\n".join(parts)


def sanitize_march_line(line: str, history: list[tuple[str, str]]) -> str:
    """Deterministically repair lines the model keeps getting wrong."""
    text = line.strip()
    text = re.sub(r"^(?:小三月|三月七|阿七|三月)\s*[:：]\s*", "", text)

    used = sum(
        text_.count("嘿嘿") for speaker, text_ in history if speaker == MARCH
    )
    if used >= 1:
        text = text.replace("嘿嘿，", "").replace("，嘿嘿", "").replace("嘿嘿", "")

    if "被邀请" in text or "邀请我来" in text or "拉我进来" in text:
        text = text.replace("我是被邀请来交流拍照的", "我是扫到二维码进来的")
        text = text.replace("被邀请来", "自己扫码")
        text = text.replace("邀请我来", "自己过来")
        text = text.replace("拉我进来", "点进来")

    text = text.replace("哇——这个我可太想试试了", "这个我还真没试过")
    text = text.strip()
    if len(text) > MAX_MARCH_CHARS:
        cut = text[:MAX_MARCH_CHARS]
        boundary = max(cut.rfind(char) for char in ("。", "！", "？", "，", "…", "~", "～"))
        if boundary >= MAX_MARCH_CHARS * 0.5:
            text = cut[: boundary + 1]
        else:
            text = cut.rstrip("，、 ") + "…"
    text = text.strip()
    text = text.strip("，。、 ")
    if text and text[-1] not in "。！？…~～":
        text += "。"
    return text


def check_march_line(line: str, history: list[tuple[str, str]]) -> str:
    """Return a correction note when the line contradicts the premise."""
    notes: list[str] = []
    for phrase in ("被邀请", "邀请我来", "邀请我进", "拉我进来", "被拉进", "拉进来的"):
        if phrase in line:
            notes.append(
                f"你说了「{phrase}」，但没有人邀请你。你是自己扫二维码进来的，"
                "改成「扫错了」「看到二维码就点了」这类说法。"
            )
            break
    used = sum(text.count("嘿嘿") for speaker, text in history if speaker == MARCH)
    if used >= 1 and "嘿嘿" in line:
        notes.append("「嘿嘿」已经用过了，这句换成别的收尾。")
    elif "嘿嘿" in line and line.count("嘿嘿") > 1:
        notes.append("「嘿嘿」一句里只能出现一次。")
    if re.match(r"^(?:小三月|三月七|阿七|三月)\s*[:：]", line):
        notes.append("不要带「小三月：」这类昵称前缀，只发你要说的那句话本身。")
    if len(line) > MAX_MARCH_CHARS:
        notes.append(f"太长了，压缩到 {MAX_MARCH_CHARS} 字以内，只留一句。")
    previous = {text for speaker, text in history if speaker == MARCH}
    if line in previous:
        notes.append("这句和之前说过的一模一样，换个说法。")
    if not previous and MARCH not in line:
        notes.append("这是你第一次发言，要报上名字「三月七」，不然群里不知道你是谁。")
    if "哇——这个我可太想试试了" in line:
        notes.append("不要照抄参考语料里的例句，用自己的话表达。")
    return " ".join(notes)


def build_npc_prompt(member: Member, history: list[tuple[str, str]], cue: str) -> str:
    parts = [
        f"你在一个叫「{GROUP_NAME}」的普通 QQ 群里，群里有：{member_list_text()}。",
        f"你的身份：{member.role}。你的说话习惯：{member.persona}",
        "群里刚来了一个不认识的新人，叫三月七。",
        "【聊天记录】\n" + transcript_text(history),
        f"【这一轮你要做的事】\n{cue}",
        (
            f"只输出你要发的那一句话本身，不超过 {MAX_NPC_CHARS} 字，"
            "不要带昵称前缀，不要加引号，不要旁白。"
        ),
    ]
    return "\n\n".join(parts)


def render_transcript(history: list[tuple[str, str]]) -> str:
    lines = [f"【群聊：{GROUP_NAME}】", f"群成员：{member_list_text()}", ""]
    for speaker, text in history:
        if speaker == "system":
            lines.append(f"（{text}）")
        else:
            lines.append(f"{speaker}：{text}")
    return "\n".join(lines)
