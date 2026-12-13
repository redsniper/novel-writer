from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.core.guidance import (
    find_negative_hits,
    negative_prompt_block,
    normalize_guidance,
    reference_prompt_block,
    select_reference_samples,
)
from backend.app.core.prompts import chapter_system, proofread_system
from backend.app.core.schemas import (
    ChapterPlan,
    CharacterBundle,
    NegativeList,
    ReferenceSample,
    StoryBrief,
    StoryOverview,
    WritingGuidance,
    WritingStyle,
)
from backend.app.core.validation import (
    has_errors,
    validate_guidance,
    validate_negative_hits,
)

HEADERS = {"Authorization": "Bearer test-token"}


def plan() -> ChapterPlan:
    return ChapterPlan(
        number=4,
        title="雨夜对峙",
        act=3,
        summary="林晚在雨夜的车站与沈砚对峙，逼他交出最后一封信。",
        purpose="把隐瞒推到临界点",
        beats=["车站相遇", "雨中争执", "他交出信"],
        pov="林晚",
        setting="旧车站",
        characters=["林晚", "沈砚"],
        conflict="追问与回避",
        turn="沈砚承认信是母亲写的",
        target_words=2000,
    )


def sample(scenario: str, text: str, notes: str = "") -> ReferenceSample:
    return ReferenceSample(scenario=scenario, text=text, notes=notes)


def test_guidance_is_empty_by_default_and_inert():
    guidance = WritingGuidance()
    assert guidance.is_empty
    assert negative_prompt_block(guidance) == ""
    assert reference_prompt_block(guidance, plan()) == ""
    assert find_negative_hits("她不禁回头，雨还在下。", guidance) == []
    assert not has_errors(validate_guidance(guidance))


def test_negative_hits_are_exact_for_latin_and_substring_for_cjk():
    guidance = WritingGuidance(
        negative=NegativeList(words=["不禁", "very"], phrases=["空气仿佛凝固"])
    )
    hits = find_negative_hits("她不禁笑了。Every very good story ends here.", guidance)
    assert [hit.text for hit in hits] == ["不禁", "very"]
    # "every" must not match the English word "very".
    assert find_negative_hits("Every story ends here.", guidance) == []
    assert find_negative_hits("空气仿佛凝固了。", guidance)[0].text == "空气仿佛凝固"


def test_normalize_guidance_dedupes_and_keeps_sample_ids():
    guidance = WritingGuidance(
        negative=NegativeList(
            words=["  不禁 ", "不禁"],
            phrases=["空气仿佛凝固"],
            styles=["不要用天气比喻命运"],
        ),
        reference_samples=[
            sample("雨夜", "雨落在车站铁皮棚上，她把信压在掌心。" * 2),
            sample("", ""),
        ],
    )
    normalized = normalize_guidance(guidance)
    assert normalized.negative.words == ["不禁"]
    assert normalized.reference_samples[0].id == "ref-001"
    assert len(normalized.reference_samples) == 1


def test_reference_samples_prioritize_matching_scenario():
    guidance = WritingGuidance(
        reference_samples=[
            sample("宴会寒暄", "杯盏相碰，她把话咽回去。" * 3),
            sample("雨夜对峙", "雨从站台边缘斜进来，他把伞收了一半。" * 3),
            sample("追逐", "脚步声在巷子里撞来撞去。" * 3),
        ]
    )
    selected = select_reference_samples(guidance, plan())
    assert selected[0].scenario == "雨夜对峙"
    assert len(selected) <= 2


def test_guidance_validation_requires_complete_samples():
    missing_text = WritingGuidance(reference_samples=[sample("雨中告别", "")])
    missing_scenario = WritingGuidance(
        reference_samples=[sample("", "雨落在站台上。" * 2)]
    )
    notes_only = WritingGuidance(
        reference_samples=[sample("", "", "只写了想借鉴什么")]
    )
    assert has_errors(validate_guidance(missing_text))
    assert has_errors(validate_guidance(missing_scenario))
    assert has_errors(validate_guidance(notes_only))
    assert not has_errors(
        validate_guidance(
            WritingGuidance(
                reference_samples=[sample("雨中告别", "雨落在站台上，她没有回头。" * 2)]
            )
        )
    )


def test_guidance_hit_validation_is_a_warning():
    guidance = WritingGuidance(negative=NegativeList(words=["不禁"]))
    issues = validate_negative_hits("她不禁笑了。", guidance)
    assert len(issues) == 1
    assert issues[0].severity == "warning"
    assert "不禁" in issues[0].message


def test_chapter_and_proofread_prompts_include_guidance_when_present():
    brief = StoryBrief(
        title="雾港来信",
        premise="女儿回到海港调查未来来信。",
        genres=["悬疑"],
        setting="雾港",
        tone="冷峻",
        pov="第三人称限知",
        audience="成年读者",
    )
    overview = StoryOverview(
        title="雾港来信",
        logline="女儿回到海港调查母亲留下的未来来信。",
        synopsis="故事梗概。" * 100,
        narrative_structure="五幕线性结构。",
        style=WritingStyle(
            voice="第三人称限知",
            sentence_rhythm="短句为主",
            dialogue_style="克制",
            imagery="海雾与旧信",
            pacing="场景推进",
        ),
        setting="雾港",
        central_conflict="查与藏",
        stakes="真相与记忆",
        ending_direction="留下守夜",
    )
    guidance = WritingGuidance(
        negative=NegativeList(
            words=["不禁"],
            phrases=["空气仿佛凝固"],
            styles=["不要用天气比喻命运"],
        ),
        reference_samples=[
            sample(
                "雨夜对峙",
                "雨从站台边缘斜进来，他把伞收了一半。" * 3,
                "只写动作，不解释心理",
            )
        ],
    )
    chapter_prompt = chapter_system(
        brief=brief,
        overview=overview,
        cast=CharacterBundle(characters=[]),
        plan=plan(),
        previous_summary="",
        previous_tail="",
        continuity="",
        language="zh-CN",
        guidance=guidance,
    )
    assert "【负向清单 · 硬性约束】" in chapter_prompt
    assert "不禁" in chapter_prompt
    assert "【场景参考样本】" in chapter_prompt
    assert "不得照抄" in chapter_prompt

    proof_prompt = proofread_system(
        brief=brief,
        overview=overview,
        chapter_text="她不禁回头。",
        chapter_summary="雨夜对峙",
        adjacent="",
        audit_issues="",
        feedback="",
        guidance=guidance,
    )
    assert "【负向清单 · 硬性约束】" in proof_prompt
    # Reference samples are drafting aids, not line-edit material.
    assert "【场景参考样本】" not in proof_prompt


def test_guidance_api_roundtrip_and_state_counters(client: TestClient):
    response = client.post(
        "/api/sessions", headers=HEADERS, json={"seed": "一个关于灯塔的故事"}
    )
    assert response.status_code == 201, response.text
    sid = response.json()["state"]["id"]

    empty = client.get(f"/api/sessions/{sid}/guidance", headers=HEADERS)
    assert empty.status_code == 200, empty.text
    assert empty.json()["guidance"]["negative"]["words"] == []
    assert empty.json()["guidance"]["reference_samples"] == []

    payload = {
        "negative": {
            "words": ["不禁", "仿佛"],
            "phrases": ["空气仿佛凝固"],
            "styles": ["不要用天气比喻命运"],
            "notes": "人物原话中的方言词除外。",
        },
        "reference_samples": [
            {
                "scenario": "雨夜对峙",
                "text": "雨从站台边缘斜进来，他把伞收了一半，没有看她。",
                "notes": "只写动作，不解释心理",
            }
        ],
    }
    saved = client.put(
        f"/api/sessions/{sid}/guidance", headers=HEADERS, json={"guidance": payload}
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["state"]["negative_count"] == 4
    assert body["state"]["reference_sample_count"] == 1
    assert body["state"]["guidance_revision"] == 1
    assert body["guidance"]["reference_samples"][0]["id"] == "ref-001"

    again = client.get(f"/api/sessions/{sid}/guidance", headers=HEADERS)
    assert again.json()["guidance"]["negative"]["words"] == ["不禁", "仿佛"]
    state = client.get(f"/api/sessions/{sid}", headers=HEADERS).json()["state"]
    assert state["negative_count"] == 4
    assert state["reference_sample_count"] == 1

    # The guidance page is projected into the wiki and passes its lint pass.
    wiki = client.app.state.services.wiki
    assert "guidance" in (
        client.app.state.services.store.read_text(sid, "index.md", default="")
    )
    assert wiki.lint(client.app.state.services.get_state(sid)) == []

    # An unchanged save does not bump the revision.
    unchanged = client.put(
        f"/api/sessions/{sid}/guidance", headers=HEADERS, json={"guidance": body["guidance"]}
    )
    assert unchanged.status_code == 200, unchanged.text
    assert unchanged.json()["state"]["guidance_revision"] == 1

    # Incomplete samples are rejected with a readable error.
    invalid = client.put(
        f"/api/sessions/{sid}/guidance",
        headers=HEADERS,
        json={"guidance": {"negative": {"words": [], "phrases": [], "styles": []},
                            "reference_samples": [{"scenario": "只有场景", "text": ""}]}},
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "VALIDATION_FAILED"

    # Clearing the feature removes the optional wiki page.
    cleared = client.put(
        f"/api/sessions/{sid}/guidance",
        headers=HEADERS,
        json={
            "guidance": {
                "negative": {"words": [], "phrases": [], "styles": [], "notes": ""},
                "reference_samples": [],
            }
        },
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["state"]["negative_count"] == 0
    assert not client.app.state.services.store._path(
        sid, "wiki", "guidance.md"
    ).exists()
    assert wiki.lint(client.app.state.services.get_state(sid)) == []
