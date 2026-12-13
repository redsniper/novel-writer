import type { StoryBrief } from "../../lib/types";
import { useDraft } from "../../lib/useDraft";
import { splitTags, cx } from "../../lib/format";
import { Button, Field, TagInput, TextArea, TextInput } from "../ui";
import type { StageProps } from "./types";

const REQUIRED: Array<keyof StoryBrief> = [
  "premise",
  "genres",
  "setting",
  "tone",
  "pov",
  "audience",
];

export function IdeasStage({
  session,
  busy,
  activeJob,
  actions,
  notify,
  openGuidance,
}: StageProps) {
  const { draft, update, dirty, markClean } = useDraft<StoryBrief>(session.brief);
  const approved = session.stages.ideas?.status === "approved";
  const locked = Boolean(activeJob);
  const missing = REQUIRED.filter((key) => {
    const value = draft[key];
    return Array.isArray(value) ? value.length === 0 : !String(value || "").trim();
  });

  async function save(confirmAfter = false) {
    if (draft.target_words < 1000 || draft.chapter_count < 5) {
      notify("目标字数至少 1000，章节数至少 5 章。", "error");
      return;
    }
    const state = await actions.saveBrief(draft);
    if (!state) return;
    markClean();
    if (confirmAfter) {
      await actions.approve("ideas");
    }
  }

  return (
    <div className="stage-body ideas-stage">
      <div className="stage-lead">
        <div>
          <p>
            先把最重要的几件事定下来：这是一个什么故事，发生在哪里，语气有多冷，
            写给谁看。右侧的编辑会追问，你也可以直接改这张卡。
          </p>
          <button
            type="button"
            className="text-link stage-lead__guidance"
            onClick={openGuidance}
          >
            {session.negative_count + session.reference_sample_count > 0
              ? `写作约束 · 已设 ${session.negative_count + session.reference_sample_count} 条`
              : "写作约束（可选）：禁用词与场景参考样本"}
          </button>
        </div>
        <div className={cx("completion-note", missing.length === 0 && "is-ready")}>
          {missing.length === 0 ? "需求已足够完整，可以确认进入梗概。" : `还差：${missing.length} 项关键信息`}
        </div>
      </div>

      <div className="paper-panel">
        <div className="paper-panel__head">
          <span className="eyebrow">STORY BRIEF</span>
          <h2>需求卡</h2>
          {dirty && <span className="dirty-mark">未保存</span>}
        </div>

        <div className="form-grid form-grid--2">
          <Field label="书名" hint="可暂空">
            <TextInput
              value={draft.title}
              onChange={(event) => update({ ...draft, title: event.target.value })}
              placeholder="未命名长篇"
              disabled={approved}
            />
          </Field>
          <Field label="目标读者">
            <TextInput
              value={draft.audience}
              onChange={(event) => update({ ...draft, audience: event.target.value })}
              placeholder="例如：喜欢文学悬疑的成年读者"
              disabled={approved}
            />
          </Field>
        </div>

        <Field label="核心构想" hint="一句话或一小段都可以">
          <TextArea
            value={draft.premise}
            onChange={(event) => update({ ...draft, premise: event.target.value })}
            rows={5}
            placeholder="谁，想要什么，被什么挡住，付出什么代价？"
            disabled={approved}
          />
        </Field>

        <div className="form-grid form-grid--2">
          <Field label="题材" hint="逗号分隔">
            <TagInput
              value={draft.genres.join("，")}
              onChange={(value) => update({ ...draft, genres: splitTags(value) })}
              placeholder="悬疑，成长"
            />
          </Field>
          <Field label="主题" hint="逗号分隔">
            <TagInput
              value={draft.themes.join("，")}
              onChange={(value) => update({ ...draft, themes: splitTags(value) })}
              placeholder="记忆，归乡，宽恕"
            />
          </Field>
        </div>

        <Field label="世界与地点">
          <TextArea
            value={draft.setting}
            onChange={(event) => update({ ...draft, setting: event.target.value })}
            rows={3}
            placeholder="时代、地域、社会氛围，以及最重要的几个场景。"
            disabled={approved}
          />
        </Field>

        <div className="form-grid form-grid--2">
          <Field label="时代">
            <TextInput
              value={draft.time_period}
              onChange={(event) => update({ ...draft, time_period: event.target.value })}
              placeholder="当代 / 民国 / 架空"
              disabled={approved}
            />
          </Field>
          <Field label="基调">
            <TextInput
              value={draft.tone}
              onChange={(event) => update({ ...draft, tone: event.target.value })}
              placeholder="冷峻克制，结尾有温度"
              disabled={approved}
            />
          </Field>
          <Field label="叙述视角">
            <TextInput
              value={draft.pov}
              onChange={(event) => update({ ...draft, pov: event.target.value })}
              placeholder="第三人称限知 / 第一人称"
              disabled={approved}
            />
          </Field>
          <Field label="时态">
            <TextInput
              value={draft.tense}
              onChange={(event) => update({ ...draft, tense: event.target.value })}
              placeholder="过去时 / 现在时"
              disabled={approved}
            />
          </Field>
        </div>

        <div className="form-grid form-grid--2">
          <Field label="目标字数" hint="中文字符">
            <TextInput
              type="number"
              min={1000}
              step={1000}
              value={draft.target_words}
              onChange={(event) =>
                update({ ...draft, target_words: Number(event.target.value) || 0 })
              }
              disabled={approved}
            />
          </Field>
          <Field label="计划章节数" hint="至少 5 章">
            <TextInput
              type="number"
              min={5}
              max={200}
              value={draft.chapter_count}
              onChange={(event) =>
                update({ ...draft, chapter_count: Number(event.target.value) || 0 })
              }
              disabled={approved}
            />
          </Field>
        </div>

        <div className="form-grid form-grid--2">
          <Field label="必须包含" hint="逗号分隔">
            <TagInput
              value={draft.must_include.join("，")}
              onChange={(value) => update({ ...draft, must_include: splitTags(value) })}
              placeholder="灯塔，旧信"
            />
          </Field>
          <Field label="明确避免" hint="逗号分隔">
            <TagInput
              value={draft.avoid.join("，")}
              onChange={(value) => update({ ...draft, avoid: splitTags(value) })}
              placeholder="无动机反转，超自然解释一切"
            />
          </Field>
        </div>

        <Field label="其他约定">
          <TextArea
            value={draft.extra_notes}
            onChange={(event) => update({ ...draft, extra_notes: event.target.value })}
            rows={3}
            placeholder="任何还没被问到的偏好、限制或参考。"
            disabled={approved}
          />
        </Field>
      </div>

      <div className="stage-footer">
        <div className="stage-footer__note">
          {approved
            ? "需求已确认。若要改设定，先重新打开这一阶段。"
            : "确认后，编辑才会用这张卡写梗概。"}
        </div>
        <div className="stage-footer__actions">
          {approved ? (
            <Button variant="secondary" onClick={() => void actions.reopen("ideas")}>
              重新打开需求
            </Button>
          ) : (
            <>
              <Button
                variant="ghost"
                icon={<span className="brush-mark">存</span>}
                loading={busy}
                disabled={!dirty || locked}
                onClick={() => void save(false)}
              >
                保存需求
              </Button>
              <Button
                variant="seal"
                icon={<span className="brush-mark">定</span>}
                loading={busy}
                disabled={locked || draft.genres.length === 0 || !draft.premise.trim()}
                onClick={() => void save(true)}
              >
                保存并确认
              </Button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
