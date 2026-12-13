"""Deterministic fake runtime for demos, blackbox tests and offline UI work.

It deliberately produces structurally valid, coherent-enough artifacts. It is
never used when a real key is present unless NOVEL_WRITER_FAKE_LLM=1 is set.
"""

from __future__ import annotations

import asyncio
import json
import re
from typing import TypeVar

from pydantic import BaseModel

from .schemas import (
    ActPlan,
    AuditIssue,
    ChapterOutput,
    ChapterPlan,
    Character,
    CharacterBundle,
    ConsistencyAudit,
    ForeshadowingItem,
    IntakeOutput,
    OutlineBundle,
    ProofreadIssue,
    ProofreadOutput,
    Question,
    QuestionOption,
    Relationship,
    StoryBrief,
    Storyline,
    StoryOverview,
    WritingStyle,
    count_words,
)
from .usage import estimate_usage

T = TypeVar("T", bound=BaseModel)


def _json_after(text: str, marker: str) -> dict:
    index = text.find(marker)
    if index < 0:
        return {}
    start = text.find("{", index)
    if start < 0:
        return {}
    try:
        value, _ = json.JSONDecoder().raw_decode(text[start:])
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}


def _brief_from_prompt(system_prompt: str) -> StoryBrief:
    data = _json_after(system_prompt, "当前需求卡：")
    if not data:
        data = _json_after(system_prompt, "需求：")
    try:
        return StoryBrief.model_validate(data) if data else StoryBrief()
    except Exception:  # noqa: BLE001 - malformed prompt context must not crash a demo
        return StoryBrief()


def _plan_from_prompt(system_prompt: str) -> ChapterPlan:
    data = _json_after(system_prompt, "本章计划（必须执行，不得越界）：")
    if not data:
        data = _json_after(system_prompt, "本章计划：")
    try:
        return ChapterPlan.model_validate(data)
    except Exception:  # noqa: BLE001 - benign fallback for a fake runtime
        return ChapterPlan(
            number=1,
            title="第一章",
            act=1,
            summary="人物进入故事。",
            purpose="建立处境",
            beats=["人物出场", "意外发生", "做出选择"],
            pov="林晚",
            setting="雾港",
            characters=["林晚"],
            conflict="去留之间",
            turn="她发现了一封不该存在的信",
            target_words=2000,
        )


def _chapter_text_from_prompt(system_prompt: str) -> str:
    match = re.search(r"---BEGIN---\n(.*?)\n---END---", system_prompt, re.DOTALL)
    return match.group(1).strip() if match else ""


def _current_user_message(prompt: str) -> str:
    """Extract the latest human message from the service's composed prompt."""
    marker = "用户新消息："
    if marker in prompt:
        value = prompt.split(marker, 1)[1]
        value = value.split("\n\n请更新", 1)[0]
        value = value.split("\n\n请直接回答", 1)[0]
        return value.strip()
    marker = "用户："
    if marker in prompt:
        value = prompt.rsplit(marker, 1)[1]
        return value.split("\n\n", 1)[0].strip()
    return prompt.strip()


def _fill_brief(brief: StoryBrief, message: str, seed: str) -> StoryBrief:
    is_new = not brief.premise.strip()
    current = _current_user_message(message)
    premise = brief.premise.strip() or current or seed.strip()
    data = brief.model_dump()
    data.update(
        {
            "title": brief.title or "雾港来信",
            "premise": premise,
            "genres": brief.genres or ["悬疑", "成长"],
            "themes": brief.themes or ["记忆", "选择", "归属"],
            "setting": brief.setting
            or "一座常年被海雾包围的南方港城，旧灯塔与废弃邮局构成故事核心。",
            "time_period": brief.time_period or "当代",
            "tone": brief.tone or "冷峻、克制，带一点潮湿的温柔",
            "pov": brief.pov or "第三人称限知，主要跟随林晚",
            "tense": brief.tense or "过去时",
            "audience": brief.audience or "喜欢文学悬疑与人物成长的成年读者",
            "target_words": brief.target_words if not is_new else 12000,
            "chapter_count": brief.chapter_count if not is_new else 6,
            "must_include": brief.must_include or ["灯塔", "未寄出的信"],
            "avoid": brief.avoid or ["超自然解释一切", "无动机的反转"],
        }
    )
    return StoryBrief.model_validate(data)


def _overview(brief: StoryBrief) -> StoryOverview:
    title = brief.title or "雾港来信"
    return StoryOverview(
        title=title,
        logline="替亡母整理旧邮局的林晚，发现一封写给自己的未来来信；她必须在灯塔熄灭前找出写信人，也找回被自己删去的童年。",
        synopsis=(
            "雾港的邮局停业前，林晚被叫回这座她逃离了十二年的港城，替刚去世的母亲整理积压的信件。"
            "她在无人认领的柜子里发现一封日期写在三个月后的信，收件人是她，字迹却与母亲一模一样。"
            "信里预言了灯塔守夜人老陶的失踪，还提到一场尚未发生的海难。林晚本想报警，却发现所有寄件记录都被撕去，"
            "只剩一枚旧邮戳指向废弃的北堤灯塔。\n\n"
            "她找到儿时玩伴周屿，如今是港务局的测绘员；两人循着邮戳追查，遇到沉默的灯塔管理员沈砚。"
            "沈砚承认自己替人保管过一批“不能寄出的信”，却拒绝说明委托人是谁。与此同时，林晚开始梦见一个穿红雨衣的女孩，"
            "梦里女孩一次次把信投进海里。她逐渐意识到，自己十二年前并非主动离开，而是被一场海难改写了记忆。\n\n"
            "调查推进到中点，林晚发现母亲当年为了救她，替她顶下了一桩纵火罪名；所谓的“未来来信”，其实是母亲生前写好的系列信，"
            "由沈砚按日期逐年寄出。沈砚是那场海难唯一的另一名幸存者，也是母亲隐藏多年的旧友。真正的对抗来自港务开发公司："
            "他们要在灯塔原址建码头，海难记录一旦公开，项目就会停摆。\n\n"
            "最低谷时，周屿被收买，交出了林晚找到的航海日志；灯塔在台风夜熄灭，沈砚失踪。林晚独自登上灯塔，"
            "在灯室里找到最后一封信和母亲留下的录音。她没有把真相交给媒体，而是选择在听证会上公开母亲的名字，"
            "承认自己记忆里的空白。结局里，灯塔没有恢复旧貌，却被改造成一座小小的海难纪念馆；林晚留下，成为新的守夜人。"
        ),
        narrative_structure=(
            "五幕式线性主线，穿插林晚的红雨衣梦境作为嵌套结构。第一幕建立雾港与来信；第二幕调查与中点揭示；"
            "第三幕台风夜灯塔熄灭，冲突集中爆发；第四幕真相公开与关系破裂；第五幕纪念馆与林晚留下。"
            "每幕结尾用一个“信”的意象回收前一幕的情绪。"
        ),
        style=WritingStyle(
            voice="第三人称限知，紧贴林晚的感官，不进入他人内心；叙述距离近，但不使用意识流。",
            sentence_rhythm="短句为主，长短交替；关键揭示用独立短段。避免连续三个以上长定语。",
            dialogue_style="对白克制，人物常答非所问；用停顿和动作替代解释。林晚回避直接说“母亲”。",
            imagery="海雾、盐霜、旧邮戳、灯油、潮湿的纸。意象从环境自然生长，不为抒情硬塞。",
            pacing="场景内推进快，场景之间留半拍；每章至少一次信息反转，结尾停在动作或未说完的话上。",
            banned_devices=[
                "空泛的‘心情复杂’",
                "用天气直接比喻人物命运",
                "结尾总结主题",
            ],
            sample_paragraph=(
                "雾从堤岸爬上来，先吞掉系船柱，再吞掉路灯。林晚把信举到灯下，纸背透出一枚圆形的邮戳，"
                "日期是三个月以后。她听见自己的呼吸变轻，像有人把屋子里的空气抽走了一半。"
                "远处灯塔亮了一次，又暗下去。她数到七，才想起自己一直捏着那枚钥匙，掌心已经被齿痕压出一个月牙。"
            ),
        ),
        themes=["记忆的自我删改", "迟到的道歉", "归属与留下"],
        setting="当代南方港城雾港；旧邮局、北堤灯塔、港务局与即将拆迁的老街。",
        central_conflict="林晚要查清未来来信的真相，而港务开发公司与她自己的记忆都在阻止她。",
        stakes="若真相被埋，母亲将永远背负罪名；若公开，林晚必须承认自己篡改了记忆，并失去刚建立的关系。",
        ending_direction="灯塔被改造为海难纪念馆，林晚留下守夜；她与周屿没有复合，但重新学会信任。",
    )


def _characters(brief: StoryBrief) -> CharacterBundle:
    return CharacterBundle(
        characters=[
            Character(
                id="char-001",
                name="林晚",
                role="protagonist",
                age="29",
                pronouns="她",
                appearance="总是穿一件洗得发白的深蓝外套，左手虎口有一道旧烫伤。",
                personality="习惯先处理事情再处理情绪；对别人的善意保持警惕，对细节近乎偏执。",
                background="十二年前离开雾港，在省城做档案修复师；母亲去世后被迫回来处理旧邮局。",
                want="尽快处理完邮局，卖掉房子，回到省城。",
                need="承认自己删改过记忆，并允许自己留下来。",
                wound="海难那夜，她为了活命丢下了红雨衣女孩。",
                arc="从逃避记忆的旁观者，变成愿意为真相承担后果的守夜人。",
                voice="句子短，常把问题反抛回去；紧张时会重复对方话里的最后一个词。",
                relationships=[
                    Relationship(
                        target="沈砚",
                        nature="互相试探的旧识",
                        tension="她知道他隐瞒了母亲的事，却需要他的帮助。",
                    ),
                    Relationship(
                        target="周屿",
                        nature="儿时玩伴",
                        tension="友情与利益之间的背叛还未发生。",
                    ),
                ],
                secrets="她并非完全不记得海难，而是主动接受过一次记忆干预。",
                notes="不要把她写成天才侦探；她的优势是修复档案的耐心。",
            ),
            Character(
                id="char-002",
                name="沈砚",
                role="antagonist",
                age="41",
                pronouns="他",
                appearance="右手少了一截小指，永远戴灰色手套；身上有煤油味。",
                personality="寡言、守规矩，把承诺看得比真相重。",
                background="海难唯一成年幸存者，受林晚母亲所托，逐年寄出那些信。",
                want="守住对林晚母亲的承诺，让灯塔体面地熄灭。",
                need="承认沉默也会伤人，停止替别人决定真相。",
                wound="海难时他先救了林晚，没能救回自己的妹妹。",
                arc="从守密者变成交出最后一封信的人。",
                voice="很少用完整句；回答前会停顿，常用“嗯”或“再说”。",
                relationships=[
                    Relationship(
                        target="林晚",
                        nature="受托人与收信人",
                        tension="他既想保护她，又必须让她自己找到真相。",
                    ),
                ],
                secrets="他保存着海难当夜的完整航海日志。",
                notes="反派不是恶人；他的对抗来自承诺，不来自贪婪。",
            ),
            Character(
                id="char-003",
                name="周屿",
                role="supporting",
                age="30",
                pronouns="他",
                appearance="晒得很黑，总背着一卷测绘图，笑起来像没睡醒。",
                personality="热络、现实，擅长在规则里找缝隙；害怕冲突。",
                background="港务局测绘员，正在参与灯塔片区的开发测绘。",
                want="拿下项目奖金，离开雾港。",
                need="明白离开不等于自由。",
                wound="父亲在旧海难中失踪，他从小被教育不要追问。",
                arc="从帮忙查案的伙伴，变成被收买的泄密者，最后在听证会上说出真相。",
                voice="爱用反问和玩笑；心虚时会过度解释。",
                relationships=[
                    Relationship(
                        target="林晚",
                        nature="旧友",
                        tension="他喜欢她，但更怕失去这次离开的机会。",
                    ),
                ],
                secrets="他早就知道开发公司改动过海难档案。",
                notes="背叛要有铺垫：他在第二幕就开始回避关键问题。",
            ),
            Character(
                id="char-004",
                name="老陶",
                role="supporting",
                age="67",
                pronouns="他",
                appearance="驼背，耳朵不好，守夜时总带一只掉漆的搪瓷缸。",
                personality="嘴硬心软，迷信老规矩。",
                background="守了四十年灯塔，妻子在海难中遇难。",
                want="让灯塔再亮最后一年。",
                need="允许自己退休，也允许别人接手。",
                wound="海难那夜他擅离职守去喝酒。",
                arc="从拒绝交钥匙，到把灯室钥匙塞进林晚手里。",
                voice="嗓门大，爱用“规矩”压人；说到妻子时会突然小声。",
                relationships=[
                    Relationship(
                        target="林晚",
                        nature="看守与闯入者",
                        tension="他不信任这个从城里回来的女人。",
                    )
                ],
                secrets="他知道沈砚一直在寄信。",
                notes="不要把老人写成工具人；他有自己的愧疚。",
            ),
            Character(
                id="char-005",
                name="阿澈",
                role="minor",
                age="12",
                pronouns="她",
                appearance="总穿一件不合身的红雨衣，鞋带永远散着。",
                personality="安静，喜欢收集别人不要的邮票。",
                background="林晚梦中女孩的现实对应；老陶的外孙女。",
                want="找到父亲留下的最后一封信。",
                need="相信大人不会再一次丢下她。",
                wound="母亲长期在外打工，她被反复寄养。",
                arc="从沉默的旁观者，成为点破邮戳秘密的人。",
                voice="说话像大人，喜欢用数字回答问题。",
                relationships=[
                    Relationship(
                        target="老陶",
                        nature="外公与外孙女",
                        tension="她怕他也突然消失。",
                    )
                ],
                secrets="她在废邮袋里藏了一枚真正的旧邮戳。",
                notes="她不是超自然存在；梦境只是林晚的记忆投射。",
            ),
        ],
        cast_notes="以林晚的调查为主线，沈砚承担隐瞒，周屿承担背叛，老陶承担传承，阿澈承担记忆的镜子。",
        relationship_notes="林晚—沈砚：信任的建立；林晚—周屿：旧友与利益；老陶—阿澈：失去与守护。",
    )


def _act_for(number: int, total: int) -> int:
    ratios = [(1, 0.15), (2, 0.30), (3, 0.20), (4, 0.20), (5, 0.15)]
    counts: dict[int, int] = {i: max(1, round(total * r)) for i, r in ratios}
    while sum(counts.values()) > total:
        for act in (2, 4, 3, 5, 1):
            if counts[act] > 1 and sum(counts.values()) > total:
                counts[act] -= 1
                break
    while sum(counts.values()) < total:
        counts[2] += 1
    idx = 0
    for act in range(1, 6):
        for _ in range(counts[act]):
            if idx == number - 1:
                return act
            idx += 1
    return 5


def _outline(brief: StoryBrief) -> OutlineBundle:
    total = max(3, min(20, brief.chapter_count))
    target = max(3000, brief.target_words)
    per = target // total
    titles = [
        "雾里的邮戳",
        "无人认领的柜子",
        "灯塔守夜人",
        "红雨衣",
        "被撕掉的记录",
        "台风前夜",
        "熄灭",
        "最后一封信",
        "听证会",
        "留下的理由",
        "潮水退去",
        "北堤的灯",
        "旧友",
        "海难日志",
        "沉默的代价",
        "回声",
        "归途",
        "盐与纸",
        "守夜",
        "纪念馆",
    ]
    chapters: list[ChapterPlan] = []
    for number in range(1, total + 1):
        act = _act_for(number, total)
        words = per if number < total else target - per * (total - 1)
        chapters.append(
            ChapterPlan(
                number=number,
                title=titles[(number - 1) % len(titles)],
                act=act,
                summary=(
                    f"林晚围绕第{number}个线索推进调查：她与沈砚、周屿的关系发生变化，"
                    f"并在潮水与旧档案之间发现一处新的矛盾。本章结束时，她对母亲的理解被改写，"
                    f"但新的代价也随之出现。"
                ),
                purpose=f"第{act}幕推进：把林晚从被动调查推向主动选择。",
                beats=[
                    f"林晚在{['旧邮局', '北堤灯塔', '港务局档案室', '老街茶馆'][number % 4]}发现异常线索",
                    "她与关键人物发生一场没有说透的对峙",
                    "线索指向一个她不愿承认的旧事实",
                    "她做出一个让处境更糟的决定",
                ],
                pov="林晚" if number % 3 else "沈砚",
                setting=["旧邮局", "北堤灯塔", "港务局档案室", "老街茶馆"][number % 4],
                characters=["林晚", "沈砚"]
                + (["周屿"] if number % 2 else [])
                + (["老陶"] if number % 4 == 0 else []),
                conflict="她想查清真相，但每一条线索都要求她先承认自己的记忆有问题。",
                turn=f"第{number}章末，她发现邮戳/日志/口供中有一处不可能是巧合的重合。",
                target_words=max(600, words),
                plants=[],
                payoffs=[],
            )
        )
    clues = [
        ForeshadowingItem(
            id="fs-001",
            label="未来日期的邮戳",
            planted_chapter=1,
            payoff_chapter=min(total, max(2, total - 1)),
            notes="最终揭示为母亲生前写好的系列信，由沈砚逐年寄出。",
        ),
        ForeshadowingItem(
            id="fs-002",
            label="沈砚戴手套的右手",
            planted_chapter=min(total, 2),
            payoff_chapter=total,
            notes="海难中为救林晚受伤，证明他一直在场。",
        ),
        ForeshadowingItem(
            id="fs-003",
            label="阿澈收藏的旧邮戳",
            planted_chapter=max(1, min(total, total // 2)),
            payoff_chapter=max(2, total - 1),
            notes="真正的寄件记录，推翻开发公司提供的档案。",
        ),
    ]
    return OutlineBundle(
        acts=[
            ActPlan(
                number=1,
                title="雾中来信",
                purpose="建立雾港、林晚的逃避与来信的异常",
                summary="林晚回到雾港，发现未来日期的信，决定暂时留下。",
            ),
            ActPlan(
                number=2,
                title="潮水下的旧事",
                purpose="展开调查、关系与中点揭示",
                summary="她与沈砚、周屿追查邮戳，发现海难记录被修改。",
            ),
            ActPlan(
                number=3,
                title="灯塔熄灭",
                purpose="冲突集中爆发",
                summary="台风夜灯塔熄灭，沈砚失踪，林晚被迫独自面对真相。",
            ),
            ActPlan(
                number=4,
                title="公开的名字",
                purpose="真相公开与关系破裂",
                summary="听证会上林晚公开母亲的名字，周屿承认泄密。",
            ),
            ActPlan(
                number=5,
                title="留下",
                purpose="收束与新的平衡",
                summary="灯塔成为纪念馆，林晚留下守夜。",
            ),
        ],
        chapters=chapters,
        storylines=[
            Storyline(
                id="line-main",
                name="未来来信",
                summary="林晚追查未来日期的信，最终发现母亲与沈砚共同留下的告别。",
                chapter_numbers=list(range(1, total + 1)),
            ),
            Storyline(
                id="line-memory",
                name="被删改的记忆",
                summary="红雨衣梦境与海难记忆逐步拼合，林晚承认自己篡改过过去。",
                chapter_numbers=list(range(2, max(3, total - 1))),
            ),
            Storyline(
                id="line-town",
                name="港务开发",
                summary="开发公司与听证会的压力，迫使每个人选择站在哪一边。",
                chapter_numbers=list(range(3, total + 1)),
            ),
        ],
        foreshadowing=clues,
        total_target_words=sum(c.target_words for c in chapters),
    )


class FakeRuntime:
    """Deterministic runtime with no network access."""

    def __init__(self) -> None:
        self.brief = StoryBrief()

    async def structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        purpose: str = "",
        temperature: float = 0.45,
        max_tokens: int = 16000,
        timeout: float = 600.0,
        thinking: bool = True,
        on_delta=None,
        on_usage=None,
    ) -> T:
        result = await self._structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=schema,
            purpose=purpose,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            thinking=thinking,
            on_delta=on_delta,
        )
        if on_usage is not None:
            output = (
                result.model_dump_json()
                if isinstance(result, BaseModel)
                else str(result)
            )
            on_usage(
                estimate_usage(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    output=output,
                    model="fake",
                )
            )
        return result

    async def _structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        purpose: str = "",
        temperature: float = 0.45,
        max_tokens: int = 16000,
        timeout: float = 600.0,
        thinking: bool = True,
        on_delta=None,
    ) -> T:
        await asyncio.sleep(0)
        if on_delta:
            await on_delta(f"（演示模式）正在生成{purpose or '内容'}…\n")
        name = schema.__name__
        if name == "IntakeOutput":
            brief = _brief_from_prompt(system_prompt)
            new_brief = _fill_brief(brief, user_prompt, "雾港来信")
            self.brief = new_brief
            return IntakeOutput(
                message=(
                    f"我把你的构想整理成了《{new_brief.title}》的需求卡：雾港、旧邮局、未来日期的信，"
                    "以及一个被迫回乡的女儿。现在补上了题材、基调、视角和篇幅。"
                    "如果这个方向可以，请确认需求；也可以直接告诉我需要改的地方。"
                ),
                questions=[
                    Question(
                        id="q-1",
                        header="结局温度",
                        question="你希望结局更偏向“留下并重建”，还是“查清真相后离开”？",
                        options=[
                            QuestionOption(
                                label="留下并重建（推荐）",
                                description="人物与地方建立新的关系，余味温暖。",
                            ),
                            QuestionOption(
                                label="真相后离开",
                                description="更冷峻，强调代价不可逆。",
                            ),
                            QuestionOption(
                                label="开放结局",
                                description="不明确去留，把选择留给读者。",
                            ),
                        ],
                    )
                ],
                brief=new_brief,
                ready_to_confirm=True,
            )  # type: ignore[return-value]
        if name == "StoryOverview":
            brief = _brief_from_prompt(system_prompt)
            return _overview(brief)  # type: ignore[return-value]
        if name == "CharacterBundle":
            brief = _brief_from_prompt(system_prompt)
            return _characters(brief)  # type: ignore[return-value]
        if name == "OutlineBundle":
            brief = _brief_from_prompt(system_prompt)
            return _outline(brief)  # type: ignore[return-value]
        if name == "ChapterOutput":
            plan = _plan_from_prompt(system_prompt)
            target = max(600, plan.target_words)
            paragraphs = [
                f"{plan.setting}的雾比昨天更低。林晚把伞收起来，肩头还是湿了一片。她听见远处灯塔的电机响了一下，又停了。",
                "「你迟到了。」沈砚站在门内，没有让开。他的右手藏在灰色手套里，像一件不愿被提起的旧物。",
                "林晚没有解释。她把那封信放在桌上，指尖压住邮戳的位置。「这个日期，你怎么解释？」",
                "沈砚看了很久。久到她以为他不会回答。然后他转身去倒水，杯底碰到桌面，发出一声很轻的响。",
                "「有些信，不是写给你现在看的。」他说。",
                "窗外有船进港，汽笛把屋子里的沉默切开。林晚忽然想起小时候，母亲也这样背对着她说话，一边擦杯子，一边把重要的事说得很轻。",
                "她走到档案柜前，拉开第三层。里面空着，只有一层薄灰。灰尘上有一道新鲜的划痕，像有人刚取走什么。",
                "「你动过这里。」她说。",
                "沈砚没有否认。他把水推过来，杯口缺了一小块。「你母亲让我等你找到这里，再把下一封给你。」",
                "林晚没有接杯子。她想起周屿说过的话：灯塔片区的档案，三年前就全部电子化了。那么这些纸，是谁留下来的？",
                "她抬头时，沈砚已经走到门口。雾从门缝里漫进来，把他的轮廓磨得很淡。",
                "「今晚别去北堤。」他说，「灯要灭了。」",
                "门合上。林晚站在原地，听见自己的心跳和远处潮水一起起落。她把信翻到背面，那里有一行更淡的字，像是写完后又擦掉的。",
                "她凑近灯下，认出母亲的字迹：别相信守灯的人。",
            ]
            text_parts: list[str] = []
            index = 0
            while count_words("\n\n".join(text_parts)) < int(target * 0.92):
                text_parts.append(paragraphs[index % len(paragraphs)])
                index += 1
                if index % 8 == 0:
                    text_parts.append(
                        f"她继续往{['灯塔', '邮局后巷', '港务局', '旧码头'][index % 4]}走，脚步把水洼踩碎。"
                    )
            text = "\n\n".join(text_parts)
            return ChapterOutput(
                number=plan.number,
                title=plan.title,
                text=text,
                summary=(
                    f"林晚在{plan.setting}与沈砚对峙，确认有人提前动过档案。沈砚交给她一封母亲留下的信，"
                    "却又警告她不要去北堤。章末，她在信背发现“别相信守灯的人”的字迹，对沈砚的信任开始动摇。"
                ),
                continuity_facts=[
                    f"林晚在{plan.setting}与沈砚见面",
                    "沈砚右手戴灰色手套",
                    "档案柜第三层被提前清空",
                    "母亲留下警告：别相信守灯的人",
                ],
                character_states=[
                    "林晚：开始怀疑沈砚，决定夜访北堤",
                    "沈砚：知道更多但选择隐瞒",
                ],
                planted=plan.plants,
                paid_off=plan.payoffs,
            )  # type: ignore[return-value]
        if name == "ConsistencyAudit":
            return ConsistencyAudit(
                summary="整体时间线连贯；有两处需要在校对阶段确认的知识边界与伏笔回收问题。",
                issues=[
                    AuditIssue(
                        id="audit-1",
                        chapter_number=2,
                        category="continuity",
                        severity="medium",
                        location="林晚与周屿的对话",
                        description="林晚此时尚未看到航海日志，却提到了日志中的具体日期。",
                        suggestion="改为她只听到周屿转述年份，不引用具体日期。",
                    ),
                    AuditIssue(
                        id="audit-2",
                        chapter_number=3,
                        category="style",
                        severity="low",
                        location="灯塔场景",
                        description="连续使用“仿佛”与“似乎”，削弱了冷峻的叙述声音。",
                        suggestion="用具体动作或感官细节替代模糊比喻。",
                    ),
                ],
            )  # type: ignore[return-value]
        if name == "ProofreadOutput":
            text = _chapter_text_from_prompt(system_prompt)
            revised = (
                text.replace("仿佛", "像是")
                .replace("似乎", "看起来")
                .replace("深深地", "")
                if text
                else ""
            )
            return ProofreadOutput(
                revised_text=revised or text,
                issues=[
                    ProofreadIssue(
                        id="proof-1",
                        category="style",
                        severity="low",
                        location="全章",
                        description="清理了模糊比喻与重复的情绪词。",
                        suggestion="已替换为更具体的动作和感官。",
                    )
                ],
                change_summary="1. 将模糊比喻改为具体感知；2. 删去重复的情绪副词；3. 保留全部情节与对白。",
            )  # type: ignore[return-value]
        raise RuntimeError(f"FakeRuntime 未实现 schema: {name}")

    async def chat(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.65,
        max_tokens: int = 4000,
        timeout: float = 300.0,
        on_delta=None,
        on_usage=None,
    ) -> str:
        text = await self._chat(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            on_delta=on_delta,
        )
        if on_usage is not None:
            on_usage(
                estimate_usage(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    output=text,
                    model="fake",
                )
            )
        return text

    async def _chat(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.65,
        max_tokens: int = 4000,
        timeout: float = 300.0,
        on_delta=None,
    ) -> str:
        text = (
            "（演示模式）我建议先把这一阶段的“确认”当作一次真正的编辑会议：先看人物是否都有独立的欲望，"
            "再看章末的转折是否改变了处境。需要改哪一处，可以直接编辑对应字段，或在重新生成时写下修改要求。"
        )
        if on_delta:
            for i in range(0, len(text), 18):
                await on_delta(text[i : i + 18])
                await asyncio.sleep(0.01)
        return text
