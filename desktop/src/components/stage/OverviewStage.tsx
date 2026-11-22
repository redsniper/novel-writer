import { useEffect, useState } from "react";
import type { StoryOverview } from "../../lib/types";
import { api, ApiError } from "../../lib/api";
import { useDraft } from "../../lib/useDraft";
import { splitTags } from "../../lib/format";
import { Button, EmptyState, Field, TagInput, TextArea, TextInput } from "../ui";
import { GenerationNotice, StageStateNote } from "./StageShared";
import type { StageProps } from "./types";

const EMPTY: StoryOverview = {
  title: "",
  logline: "",
  synopsis: "",
  narrative_structure: "",
  style: {
    voice: "",
    sentence_rhythm: "",
    dialogue_style: "",
    imagery: "",
    pacing: "",
    banned_devices: [],
    sample_paragraph: "",
  },
  themes: [],
  setting: "",
  central_conflict: "",
  stakes: "",
  ending_direction: "",
};

export function OverviewStage({
  session,
  busy,
  activeJob,
  actions,
  notify,
}: StageProps) {
  const [overview, setOverview] = useState<StoryOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [feedback, setFeedback] = useState("");
  const [showFeedback, setShowFeedback] = useState(false);
  const { draft, update, dirty, markClean } = useDraft<StoryOverview>(
    overview ?? EMPTY,
  );
  const approved = session.stages.overview?.status === "approved";
  const revision = session.stages.overview?.revision ?? 0;

  useEffect(() => {
    let cancelled = false;
    const status = session.stages.overview?.status;
    if (status === "ready" || status === "locked") {
      setOverview(null);
      setLoading(false);
      return () => {
        cancelled = true;
      };
    }
    setLoading(true);
    api
      .getArtifact<StoryOverview>(session.id, "overview")
      .then((value) => {
        if (!cancelled) setOverview(value);
      })
      .catch((error) => {
        if (cancelled) return;
        if (error instanceof ApiError && error.status === 404) {
          setOverview(null);
        } else {
          notify(error instanceof Error ? error.message : "读取梗概失败。", "error");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [session.id, revision, session.stages.overview?.status, notify]);

  async function save() {
    const state = await actions.saveOverview(draft);
    if (state) {
      markClean();
      setOverview(draft);
    }
  }

  async function regenerate() {
    const job = await actions.generateStage("overview", feedback);
    if (job) {
      setShowFeedback(false);
      setFeedback("");
    }
  }

  if (loading && !overview) {
    return (
      <div className="stage-body">
        <div className="paper-panel paper-panel--loading">
          <span className="ink-pulse" />
          <p>正在翻开故事梗概…</p>
        </div>
      </div>
    );
  }

  if (!overview) {
    return (
      <div className="stage-body">
        <GenerationNotice job={activeJob} label="正在写故事梗概" />
        <EmptyState
          seal="纲"
          title="故事还没有骨架"
          description="需求已经确认。现在让编辑根据你的世界、人物与代价，写出一版可以支撑章纲的故事梗概。"
          action={
            <div className="empty-action">
              <Button
                variant="seal"
                loading={busy}
                disabled={Boolean(activeJob)}
                icon={<span className="brush-mark">起</span>}
                onClick={() => void regenerate()}
              >
                生成故事梗概
              </Button>
              <span className="empty-action__hint">通常需要一到三分钟</span>
            </div>
          }
        />
      </div>
    );
  }

  return (
    <div className="stage-body">
      <StageStateNote
        status={session.stages.overview?.status || "ready"}
        approvedText="梗概已确认，接下来设计人物。"
        reviewText="读一遍梗概、结构与风格。确认后才会进入人物设计。"
      />
      <GenerationNotice job={activeJob} label="正在重写故事梗概" />

      <div className="overview-title-block">
        <div className="eyebrow">THE STORY</div>
        <h2>{draft.title || "未命名"}</h2>
        <p>{draft.logline}</p>
      </div>

      <div className="paper-panel">
        <div className="paper-panel__head">
          <span className="eyebrow">OVERVIEW</span>
          <h2>故事梗概</h2>
          {dirty && <span className="dirty-mark">未保存</span>}
        </div>

        <div className="form-grid form-grid--2">
          <Field label="书名">
            <TextInput
              value={draft.title}
              onChange={(event) => update({ ...draft, title: event.target.value })}
              disabled={approved}
            />
          </Field>
          <Field label="一句话梗概">
            <TextInput
              value={draft.logline}
              onChange={(event) => update({ ...draft, logline: event.target.value })}
              disabled={approved}
            />
          </Field>
        </div>

        <Field label="故事梗概" hint="按五幕推进，写清转折与结局方向">
          <TextArea
            className="text-area text-area--manuscript"
            value={draft.synopsis}
            onChange={(event) => update({ ...draft, synopsis: event.target.value })}
            rows={18}
            disabled={approved}
          />
        </Field>
      </div>

      <div className="paper-panel">
        <div className="paper-panel__head">
          <span className="eyebrow">STRUCTURE & STYLE</span>
          <h2>叙事与笔法</h2>
        </div>
        <Field label="叙事结构" hint="五幕如何分配、时间线、嵌套结构">
          <TextArea
            value={draft.narrative_structure}
            onChange={(event) =>
              update({ ...draft, narrative_structure: event.target.value })
            }
            rows={4}
            disabled={approved}
          />
        </Field>

        <div className="form-grid form-grid--2">
          <Field label="叙述声音">
            <TextArea
              value={draft.style.voice}
              onChange={(event) =>
                update({ ...draft, style: { ...draft.style, voice: event.target.value } })
              }
              rows={3}
              disabled={approved}
            />
          </Field>
          <Field label="句式与节奏">
            <TextArea
              value={draft.style.sentence_rhythm}
              onChange={(event) =>
                update({
                  ...draft,
                  style: { ...draft.style, sentence_rhythm: event.target.value },
                })
              }
              rows={3}
              disabled={approved}
            />
          </Field>
          <Field label="对白风格">
            <TextArea
              value={draft.style.dialogue_style}
              onChange={(event) =>
                update({
                  ...draft,
                  style: { ...draft.style, dialogue_style: event.target.value },
                })
              }
              rows={3}
              disabled={approved}
            />
          </Field>
          <Field label="意象系统">
            <TextArea
              value={draft.style.imagery}
              onChange={(event) =>
                update({ ...draft, style: { ...draft.style, imagery: event.target.value } })
              }
              rows={3}
              disabled={approved}
            />
          </Field>
          <Field label="推进与留白">
            <TextArea
              value={draft.style.pacing}
              onChange={(event) =>
                update({ ...draft, style: { ...draft.style, pacing: event.target.value } })
              }
              rows={3}
              disabled={approved}
            />
          </Field>
          <Field label="避免的写法" hint="逗号分隔">
            <TagInput
              value={draft.style.banned_devices.join("，")}
              onChange={(value) =>
                update({
                  ...draft,
                  style: { ...draft.style, banned_devices: splitTags(value) },
                })
              }
              placeholder="空泛抒情，命运隐喻"
            />
          </Field>
        </div>

        <Field label="风格示例">
          <TextArea
            value={draft.style.sample_paragraph}
            onChange={(event) =>
              update({
                ...draft,
                style: { ...draft.style, sample_paragraph: event.target.value },
              })
            }
            rows={5}
            disabled={approved}
          />
        </Field>
      </div>

      <div className="paper-panel">
        <div className="paper-panel__head">
          <span className="eyebrow">THE ARGUMENT</span>
          <h2>主题、世界与赌注</h2>
        </div>
        <div className="form-grid form-grid--2">
          <Field label="主题" hint="逗号分隔">
            <TagInput
              value={draft.themes.join("，")}
              onChange={(value) => update({ ...draft, themes: splitTags(value) })}
            />
          </Field>
          <Field label="世界">
            <TextInput
              value={draft.setting}
              onChange={(event) => update({ ...draft, setting: event.target.value })}
              disabled={approved}
            />
          </Field>
          <Field label="核心冲突">
            <TextArea
              value={draft.central_conflict}
              onChange={(event) =>
                update({ ...draft, central_conflict: event.target.value })
              }
              rows={3}
              disabled={approved}
            />
          </Field>
          <Field label="失败代价">
            <TextArea
              value={draft.stakes}
              onChange={(event) => update({ ...draft, stakes: event.target.value })}
              rows={3}
              disabled={approved}
            />
          </Field>
        </div>
        <Field label="结局方向">
          <TextArea
            value={draft.ending_direction}
            onChange={(event) =>
              update({ ...draft, ending_direction: event.target.value })
            }
            rows={3}
            disabled={approved}
          />
        </Field>
      </div>

      {showFeedback && !approved && (
        <div className="feedback-box">
          <Field label="重新生成时，请编辑注意" hint="会覆盖当前梗概">
            <TextArea
              value={feedback}
              onChange={(event) => setFeedback(event.target.value)}
              rows={3}
              placeholder="例如：把结局改得更冷一些，不要和解。"
            />
          </Field>
          <div className="feedback-box__actions">
            <Button variant="ghost" onClick={() => setShowFeedback(false)}>
              取消
            </Button>
            <Button
              loading={busy}
              disabled={Boolean(activeJob)}
              onClick={() => void regenerate()}
            >
              重新生成
            </Button>
          </div>
        </div>
      )}

      <div className="stage-footer">
        <div className="stage-footer__note">
          {approved
            ? "梗概已确认。要改结构，先重新打开这一阶段。"
            : dirty
              ? "先保存修改，再确认。"
              : "确认后进入人物设计。"}
        </div>
        <div className="stage-footer__actions">
          {approved ? (
            <Button variant="secondary" onClick={() => void actions.reopen("overview")}>
              重新打开梗概
            </Button>
          ) : (
            <>
              <Button
                variant="ghost"
                loading={busy}
                disabled={!dirty || Boolean(activeJob)}
                onClick={() => void save()}
              >
                保存修改
              </Button>
              <Button
                variant="ghost"
                disabled={Boolean(activeJob)}
                onClick={() => setShowFeedback((value) => !value)}
              >
                重新生成
              </Button>
              <Button
                variant="seal"
                icon={<span className="brush-mark">定</span>}
                loading={busy}
                disabled={dirty || Boolean(activeJob)}
                onClick={() => void actions.approve("overview")}
              >
                确认并设计人物
              </Button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
