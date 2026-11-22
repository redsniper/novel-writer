import { useEffect, useMemo, useState } from "react";
import type { ChapterPlan, OutlineBundle } from "../../lib/types";
import { api, ApiError } from "../../lib/api";
import { useDraft } from "../../lib/useDraft";
import { cx, fromLines, splitTags, toLines } from "../../lib/format";
import { Button, EmptyState, Field, TextArea, TextInput } from "../ui";
import { GenerationNotice, StageStateNote } from "./StageShared";
import type { StageProps } from "./types";

const EMPTY: OutlineBundle = {
  acts: [],
  chapters: [],
  storylines: [],
  foreshadowing: [],
  total_target_words: 0,
};

export function OutlineStage({
  session,
  busy,
  activeJob,
  actions,
  notify,
}: StageProps) {
  const [outline, setOutline] = useState<OutlineBundle | null>(null);
  const [loading, setLoading] = useState(true);
  const [selectedAct, setSelectedAct] = useState(1);
  const [selectedChapter, setSelectedChapter] = useState<number | null>(null);
  const [feedback, setFeedback] = useState("");
  const [showFeedback, setShowFeedback] = useState(false);
  const { draft, update, dirty, markClean } = useDraft<OutlineBundle>(outline ?? EMPTY);
  const approved = session.stages.outline?.status === "approved";
  const revision = session.stages.outline?.revision ?? 0;

  useEffect(() => {
    let cancelled = false;
    const status = session.stages.outline?.status;
    if (status === "ready" || status === "locked") {
      setOutline(null);
      setLoading(false);
      return () => {
        cancelled = true;
      };
    }
    setLoading(true);
    api
      .getOutline(session.id)
      .then((value) => {
        if (!cancelled) {
          setOutline(value);
          setSelectedChapter(value.chapters[0]?.number ?? null);
          setSelectedAct(value.chapters[0]?.act ?? 1);
        }
      })
      .catch((error) => {
        if (cancelled) return;
        if (error instanceof ApiError && error.status === 404) setOutline(null);
        else notify(error instanceof Error ? error.message : "读取章纲失败。", "error");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [session.id, revision, session.stages.outline?.status, notify]);

  const chapter = useMemo(
    () => draft.chapters.find((item) => item.number === selectedChapter) || null,
    [draft.chapters, selectedChapter],
  );
  const act = draft.acts.find((item) => item.number === selectedAct);
  const total = draft.chapters.reduce((sum, item) => sum + (item.target_words || 0), 0);

  function patchChapter(patch: Partial<ChapterPlan>) {
    if (!chapter) return;
    update({
      ...draft,
      chapters: draft.chapters.map((item) =>
        item.number === chapter.number ? { ...item, ...patch } : item,
      ),
    });
  }

  function patchAct(patch: { title?: string; purpose?: string; summary?: string }) {
    update({
      ...draft,
      acts: draft.acts.map((item) =>
        item.number === selectedAct ? { ...item, ...patch } : item,
      ),
    });
  }

  async function save() {
    const normalized = { ...draft, total_target_words: total };
    const state = await actions.saveOutline(normalized);
    if (state) {
      markClean();
      setOutline(normalized);
    }
  }

  async function regenerate() {
    const job = await actions.generateStage("outline", feedback);
    if (job) {
      setShowFeedback(false);
      setFeedback("");
    }
  }

  if (loading && !outline) {
    return (
      <div className="stage-body">
        <div className="paper-panel paper-panel--loading">
          <span className="ink-pulse" />
          <p>正在铺开五幕章纲…</p>
        </div>
      </div>
    );
  }

  if (!outline || outline.chapters.length === 0) {
    return (
      <div className="stage-body">
        <GenerationNotice job={activeJob} label="正在拆分五幕章纲" />
        <EmptyState
          seal="纲"
          title="还没有章纲"
          description="编辑会把梗概拆成可执行的章节：每一章的功能、冲突、转折、视角与伏笔，都要落在纸面上。"
          action={
            <Button
              variant="seal"
              loading={busy}
              disabled={Boolean(activeJob)}
              onClick={() => void regenerate()}
            >
              生成五幕章纲
            </Button>
          }
        />
      </div>
    );
  }

  return (
    <div className="stage-body">
      <StageStateNote
        status={session.stages.outline?.status || "ready"}
        approvedText="章纲已确认。可以开始逐章落笔。"
        reviewText="检查每一章是否有不可逆的变化，以及每条伏笔是否都有回收。"
      />
      <GenerationNotice job={activeJob} label="正在重写章纲" />

      <div className="outline-summary">
        <div>
          <span>五幕</span>
          <strong>{draft.acts.length}</strong>
        </div>
        <div>
          <span>章节</span>
          <strong>{draft.chapters.length}</strong>
        </div>
        <div>
          <span>目标字数</span>
          <strong>{total.toLocaleString("zh-CN")}</strong>
        </div>
        <div>
          <span>伏笔</span>
          <strong>{draft.foreshadowing.length}</strong>
        </div>
      </div>

      <div className="outline-layout">
        <div className="outline-nav">
          {draft.acts.map((item) => {
            const chapters = draft.chapters.filter((chapter) => chapter.act === item.number);
            return (
              <section key={item.number} className="act-block">
                <button
                  className={cx("act-block__head", selectedAct === item.number && "is-active")}
                  onClick={() => setSelectedAct(item.number)}
                >
                  <span className="act-block__number">第{item.number}幕</span>
                  <span>
                    <strong>{item.title}</strong>
                    <em>{chapters.length} 章</em>
                  </span>
                </button>
                {selectedAct === item.number && (
                  <ol className="chapter-nav">
                    {chapters.map((chapter) => (
                      <li key={chapter.number}>
                        <button
                          className={cx(
                            "chapter-nav__item",
                            selectedChapter === chapter.number && "is-active",
                          )}
                          onClick={() => setSelectedChapter(chapter.number)}
                        >
                          <span>{String(chapter.number).padStart(2, "0")}</span>
                          <span>
                            <strong>{chapter.title}</strong>
                            <em>{chapter.target_words} 字</em>
                          </span>
                        </button>
                      </li>
                    ))}
                  </ol>
                )}
              </section>
            );
          })}
        </div>

        <div className="outline-editor">
          {act && (
            <div className="paper-panel paper-panel--compact">
              <div className="paper-panel__head">
                <span className="eyebrow">ACT {act.number}</span>
                <h2>第{act.number}幕</h2>
              </div>
              <Field label="幕标题">
                <TextInput
                  value={act.title}
                  onChange={(event) => patchAct({ title: event.target.value })}
                  disabled={approved}
                />
              </Field>
              <Field label="这一幕的功能">
                <TextArea
                  value={act.purpose}
                  onChange={(event) => patchAct({ purpose: event.target.value })}
                  rows={2}
                  disabled={approved}
                />
              </Field>
              <Field label="幕摘要">
                <TextArea
                  value={act.summary}
                  onChange={(event) => patchAct({ summary: event.target.value })}
                  rows={3}
                  disabled={approved}
                />
              </Field>
            </div>
          )}

          {chapter && (
            <div className="paper-panel paper-panel--compact">
              <div className="paper-panel__head">
                <span className="eyebrow">CHAPTER {chapter.number}</span>
                <h2>
                  第{chapter.number}章 · {chapter.title}
                </h2>
              </div>
              <div className="form-grid form-grid--2">
                <Field label="章节标题">
                  <TextInput
                    value={chapter.title}
                    onChange={(event) => patchChapter({ title: event.target.value })}
                    disabled={approved}
                  />
                </Field>
                <Field label="目标字数">
                  <TextInput
                    type="number"
                    min={300}
                    value={chapter.target_words}
                    onChange={(event) =>
                      patchChapter({ target_words: Number(event.target.value) || 0 })
                    }
                    disabled={approved}
                  />
                </Field>
                <Field label="视角人物">
                  <TextInput
                    value={chapter.pov}
                    onChange={(event) => patchChapter({ pov: event.target.value })}
                    disabled={approved}
                  />
                </Field>
                <Field label="地点">
                  <TextInput
                    value={chapter.setting}
                    onChange={(event) => patchChapter({ setting: event.target.value })}
                    disabled={approved}
                  />
                </Field>
              </div>
              <Field label="本章梗概">
                <TextArea
                  value={chapter.summary}
                  onChange={(event) => patchChapter({ summary: event.target.value })}
                  rows={4}
                  disabled={approved}
                />
              </Field>
              <Field label="叙事功能">
                <TextArea
                  value={chapter.purpose}
                  onChange={(event) => patchChapter({ purpose: event.target.value })}
                  rows={2}
                  disabled={approved}
                />
              </Field>
              <Field label="场景节拍" hint="每行一个">
                <TextArea
                  value={fromLines(chapter.beats)}
                  onChange={(event) => patchChapter({ beats: toLines(event.target.value) })}
                  rows={5}
                  disabled={approved}
                />
              </Field>
              <div className="form-grid form-grid--2">
                <Field label="核心冲突">
                  <TextArea
                    value={chapter.conflict}
                    onChange={(event) => patchChapter({ conflict: event.target.value })}
                    rows={2}
                    disabled={approved}
                  />
                </Field>
                <Field label="本章转折">
                  <TextArea
                    value={chapter.turn}
                    onChange={(event) => patchChapter({ turn: event.target.value })}
                    rows={2}
                    disabled={approved}
                  />
                </Field>
              </div>
              <Field label="出场人物" hint="逗号分隔，必须是人物表中的姓名">
                <TextInput
                  value={chapter.characters.join("，")}
                  onChange={(event) =>
                    patchChapter({ characters: splitTags(event.target.value) })
                  }
                  disabled={approved}
                />
              </Field>
              <div className="clue-row">
                <span>
                  埋设 <code>{chapter.plants.join("、") || "—"}</code>
                </span>
                <span>
                  回收 <code>{chapter.payoffs.join("、") || "—"}</code>
                </span>
                <span className="clue-row__note">伏笔归属由下方矩阵决定</span>
              </div>
            </div>
          )}
        </div>
      </div>

      <div className="paper-panel">
        <div className="paper-panel__head">
          <span className="eyebrow">FORESHADOWING MATRIX</span>
          <h2>伏笔与回收</h2>
        </div>
        <div className="clue-table">
          <div className="clue-table__head">
            <span>ID</span>
            <span>内容</span>
            <span>埋设</span>
            <span>回收</span>
            <span>状态</span>
          </div>
          {draft.foreshadowing.map((item, index) => (
            <div className="clue-table__row" key={item.id}>
              <code>{item.id}</code>
              <TextInput
                value={item.label}
                onChange={(event) =>
                  update({
                    ...draft,
                    foreshadowing: draft.foreshadowing.map((clue, clueIndex) =>
                      clueIndex === index ? { ...clue, label: event.target.value } : clue,
                    ),
                  })
                }
                disabled={approved}
              />
              <TextInput
                type="number"
                min={1}
                max={draft.chapters.length}
                value={item.planted_chapter}
                onChange={(event) =>
                  update({
                    ...draft,
                    foreshadowing: draft.foreshadowing.map((clue, clueIndex) =>
                      clueIndex === index
                        ? { ...clue, planted_chapter: Number(event.target.value) || 1 }
                        : clue,
                    ),
                  })
                }
                disabled={approved}
              />
              <TextInput
                type="number"
                min={1}
                max={draft.chapters.length}
                value={item.payoff_chapter}
                onChange={(event) =>
                  update({
                    ...draft,
                    foreshadowing: draft.foreshadowing.map((clue, clueIndex) =>
                      clueIndex === index
                        ? { ...clue, payoff_chapter: Number(event.target.value) || 1 }
                        : clue,
                    ),
                  })
                }
                disabled={approved}
              />
              <span className="clue-status">{item.status}</span>
            </div>
          ))}
        </div>
        <div className="storyline-strip">
          {draft.storylines.map((line) => (
            <div key={line.id} className="storyline">
              <strong>{line.name}</strong>
              <p>{line.summary}</p>
              <span>{line.chapter_numbers.map((n) => `第${n}章`).join(" · ")}</span>
            </div>
          ))}
        </div>
      </div>

      {showFeedback && !approved && (
        <div className="feedback-box">
          <Field label="重新生成章纲时，请编辑注意" hint="会覆盖当前章纲">
            <TextArea
              value={feedback}
              onChange={(event) => setFeedback(event.target.value)}
              rows={3}
              placeholder="例如：第三幕的反转提前到第八章，结尾不要落到和解。"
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
            ? "章纲已确认。要改结构，先重新打开。"
            : dirty
              ? "先保存修改，再确认。"
              : "确认后，章节会按这个顺序逐章生成。"}
        </div>
        <div className="stage-footer__actions">
          {approved ? (
            <Button variant="secondary" onClick={() => void actions.reopen("outline")}>
              重新打开章纲
            </Button>
          ) : (
            <>
              <Button
                variant="ghost"
                loading={busy}
                disabled={!dirty || Boolean(activeJob)}
                onClick={() => void save()}
              >
                保存章纲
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
                onClick={() => void actions.approve("outline")}
              >
                确认并开始写
              </Button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
