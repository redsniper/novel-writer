import { useEffect, useState } from "react";
import type { Character, CharacterBundle, Relationship } from "../../lib/types";
import { ROLE_LABELS } from "../../lib/types";
import { api, ApiError } from "../../lib/api";
import { useDraft } from "../../lib/useDraft";
import { cx } from "../../lib/format";
import { Button, EmptyState, Field, TextArea, TextInput } from "../ui";
import { GenerationNotice, StageStateNote } from "./StageShared";
import type { StageProps } from "./types";

const EMPTY: CharacterBundle = { characters: [], cast_notes: "", relationship_notes: "" };

function newCharacter(index: number): Character {
  return {
    id: "",
    name: `新角色 ${index + 1}`,
    role: "supporting",
    age: "",
    pronouns: "",
    appearance: "",
    personality: "",
    background: "",
    want: "",
    need: "",
    wound: "",
    arc: "",
    voice: "",
    relationships: [],
    secrets: "",
    notes: "",
  };
}

export function CharactersStage({
  session,
  busy,
  activeJob,
  actions,
  notify,
}: StageProps) {
  const [bundle, setBundle] = useState<CharacterBundle | null>(null);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState(0);
  const [feedback, setFeedback] = useState("");
  const [showFeedback, setShowFeedback] = useState(false);
  const { draft, update, dirty, markClean } = useDraft<CharacterBundle>(
    bundle ?? EMPTY,
  );
  const approved = session.stages.characters?.status === "approved";
  const revision = session.stages.characters?.revision ?? 0;

  useEffect(() => {
    let cancelled = false;
    const status = session.stages.characters?.status;
    if (status === "ready" || status === "locked") {
      setBundle(null);
      setLoading(false);
      return () => {
        cancelled = true;
      };
    }
    setLoading(true);
    api
      .getArtifact<CharacterBundle>(session.id, "characters")
      .then((value) => {
        if (!cancelled) {
          setBundle(value);
          setSelected(0);
        }
      })
      .catch((error) => {
        if (cancelled) return;
        if (error instanceof ApiError && error.status === 404) setBundle(null);
        else notify(error instanceof Error ? error.message : "读取人物失败。", "error");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [session.id, revision, session.stages.characters?.status, notify]);

  const character = draft.characters[selected];

  function patchCharacter(patch: Partial<Character>) {
    update({
      ...draft,
      characters: draft.characters.map((item, index) =>
        index === selected ? { ...item, ...patch } : item,
      ),
    });
  }

  function patchRelationship(index: number, patch: Partial<Relationship>) {
    patchCharacter({
      relationships: character.relationships.map((relation, relationIndex) =>
        relationIndex === index ? { ...relation, ...patch } : relation,
      ),
    });
  }

  async function save() {
    const state = await actions.saveCharacters(draft);
    if (state) {
      markClean();
      setBundle(draft);
    }
  }

  async function regenerate() {
    const job = await actions.generateStage("characters", feedback);
    if (job) {
      setShowFeedback(false);
      setFeedback("");
    }
  }

  if (loading && !bundle) {
    return (
      <div className="stage-body">
        <div className="paper-panel paper-panel--loading">
          <span className="ink-pulse" />
          <p>正在翻开人物档案…</p>
        </div>
      </div>
    );
  }

  if (!bundle || draft.characters.length === 0) {
    return (
      <div className="stage-body">
        <GenerationNotice job={activeJob} label="正在设计人物" />
        <EmptyState
          seal="人"
          title="还没有人走进这个故事"
          description="编辑会根据梗概设计一组能互相制造压力的人：谁想要什么，谁在阻挡，谁会在关键时刻改变。"
          action={
            <Button
              variant="seal"
              loading={busy}
              disabled={Boolean(activeJob)}
              onClick={() => void regenerate()}
            >
              设计主要人物
            </Button>
          }
        />
      </div>
    );
  }

  return (
    <div className="stage-body">
      <StageStateNote
        status={session.stages.characters?.status || "ready"}
        approvedText="人物表已确认。接下来拆五幕章纲。"
        reviewText="逐张检查人物卡：目标、需求、创伤与弧光是否真的互相拉扯。"
      />
      <GenerationNotice job={activeJob} label="正在重写人物表" />

      <div className="character-layout">
        <div className="character-column">
          <div className="cast-toolbar">
            <span>{draft.characters.length} 位角色</span>
            {!approved && (
              <Button
                variant="ghost"
                size="sm"
                icon={<span className="brush-mark">添</span>}
                onClick={() => {
                  const next = [...draft.characters, newCharacter(draft.characters.length)];
                  update({ ...draft, characters: next });
                  setSelected(next.length - 1);
                }}
              >
                加一位
              </Button>
            )}
          </div>
          <div className="character-grid">
            {draft.characters.map((item, index) => (
              <button
                key={`${item.id}-${index}`}
                className={cx(
                  "character-card",
                  selected === index && "is-active",
                  `is-${item.role}`,
                )}
                onClick={() => setSelected(index)}
              >
                <div className="character-card__head">
                  <span className="character-card__initial">{item.name.slice(0, 1)}</span>
                  <span className="character-card__role">
                    {ROLE_LABELS[item.role] || item.role}
                  </span>
                </div>
                <h3>{item.name || "未命名"}</h3>
                <p>{item.want || item.personality || "还没有写目标。"}</p>
                <span className="character-card__arc">{item.arc || "弧光待定"}</span>
              </button>
            ))}
          </div>
          <div className="cast-notes">
            <Field label="群像说明">
              <TextArea
                value={draft.cast_notes}
                onChange={(event) => update({ ...draft, cast_notes: event.target.value })}
                rows={3}
                disabled={approved}
              />
            </Field>
            <Field label="关系网络">
              <TextArea
                value={draft.relationship_notes}
                onChange={(event) =>
                  update({ ...draft, relationship_notes: event.target.value })
                }
                rows={3}
                disabled={approved}
              />
            </Field>
          </div>
        </div>

        {character && (
          <div className="character-editor">
            <div className="character-editor__head">
              <div>
                <div className="eyebrow">CHARACTER CARD</div>
                <h2>{character.name || "未命名"}</h2>
              </div>
              {!approved && draft.characters.length > 1 && (
                <button
                  className="text-link text-link--danger"
                  onClick={() => {
                    if (!window.confirm(`删除人物「${character.name}」？`)) return;
                    const next = draft.characters.filter((_, index) => index !== selected);
                    update({ ...draft, characters: next });
                    setSelected(Math.max(0, selected - 1));
                  }}
                >
                  删除
                </button>
              )}
            </div>

            <div className="form-grid form-grid--2">
              <Field label="姓名">
                <TextInput
                  value={character.name}
                  onChange={(event) => patchCharacter({ name: event.target.value })}
                  disabled={approved}
                />
              </Field>
              <Field label="角色功能">
                <select
                  className="text-input"
                  value={character.role}
                  onChange={(event) => patchCharacter({ role: event.target.value })}
                  disabled={approved}
                >
                  <option value="protagonist">主角</option>
                  <option value="antagonist">对抗者</option>
                  <option value="supporting">重要配角</option>
                  <option value="minor">次要角色</option>
                </select>
              </Field>
              <Field label="年龄">
                <TextInput
                  value={character.age}
                  onChange={(event) => patchCharacter({ age: event.target.value })}
                  disabled={approved}
                />
              </Field>
              <Field label="称呼 / 代词">
                <TextInput
                  value={character.pronouns}
                  onChange={(event) => patchCharacter({ pronouns: event.target.value })}
                  disabled={approved}
                />
              </Field>
            </div>

            <Field label="有用途的外貌细节">
              <TextArea
                value={character.appearance}
                onChange={(event) => patchCharacter({ appearance: event.target.value })}
                rows={2}
                disabled={approved}
              />
            </Field>
            <Field label="性格与行为模式">
              <TextArea
                value={character.personality}
                onChange={(event) => patchCharacter({ personality: event.target.value })}
                rows={3}
                disabled={approved}
              />
            </Field>
            <Field label="前史与处境">
              <TextArea
                value={character.background}
                onChange={(event) => patchCharacter({ background: event.target.value })}
                rows={3}
                disabled={approved}
              />
            </Field>

            <div className="form-grid form-grid--2">
              <Field label="外部目标" hint="想要">
                <TextArea
                  value={character.want}
                  onChange={(event) => patchCharacter({ want: event.target.value })}
                  rows={3}
                  disabled={approved}
                />
              </Field>
              <Field label="内在需求" hint="需要">
                <TextArea
                  value={character.need}
                  onChange={(event) => patchCharacter({ need: event.target.value })}
                  rows={3}
                  disabled={approved}
                />
              </Field>
              <Field label="创伤 / 恐惧">
                <TextArea
                  value={character.wound}
                  onChange={(event) => patchCharacter({ wound: event.target.value })}
                  rows={3}
                  disabled={approved}
                />
              </Field>
              <Field label="人物弧光">
                <TextArea
                  value={character.arc}
                  onChange={(event) => patchCharacter({ arc: event.target.value })}
                  rows={3}
                  disabled={approved}
                />
              </Field>
            </div>

            <Field label="说话方式">
              <TextArea
                value={character.voice}
                onChange={(event) => patchCharacter({ voice: event.target.value })}
                rows={2}
                disabled={approved}
              />
            </Field>
            <Field label="秘密与揭示时机">
              <TextArea
                value={character.secrets}
                onChange={(event) => patchCharacter({ secrets: event.target.value })}
                rows={2}
                disabled={approved}
              />
            </Field>

            <div className="relationship-editor">
              <div className="relationship-editor__head">
                <span className="field__label">关系</span>
                {!approved && (
                  <button
                    className="text-link"
                    onClick={() =>
                      patchCharacter({
                        relationships: [
                          ...character.relationships,
                          {
                            target: draft.characters.find((c) => c.name !== character.name)?.name || "",
                            nature: "",
                            tension: "",
                          },
                        ],
                      })
                    }
                  >
                    + 添加关系
                  </button>
                )}
              </div>
              {character.relationships.map((relation, index) => (
                <div className="relationship-row" key={index}>
                  <select
                    className="text-input"
                    value={relation.target}
                    onChange={(event) =>
                      patchRelationship(index, { target: event.target.value })
                    }
                    disabled={approved}
                  >
                    <option value="">选择对象</option>
                    {draft.characters
                      .filter((item) => item.name !== character.name)
                      .map((item) => (
                        <option key={item.name} value={item.name}>
                          {item.name}
                        </option>
                      ))}
                  </select>
                  <input
                    className="text-input"
                    value={relation.nature}
                    placeholder="关系性质"
                    onChange={(event) =>
                      patchRelationship(index, { nature: event.target.value })
                    }
                    disabled={approved}
                  />
                  <input
                    className="text-input"
                    value={relation.tension}
                    placeholder="未解张力"
                    onChange={(event) =>
                      patchRelationship(index, { tension: event.target.value })
                    }
                    disabled={approved}
                  />
                  {!approved && (
                    <button
                      className="icon-btn"
                      aria-label="删除关系"
                      onClick={() =>
                        patchCharacter({
                          relationships: character.relationships.filter(
                            (_, relationIndex) => relationIndex !== index,
                          ),
                        })
                      }
                    >
                      ×
                    </button>
                  )}
                </div>
              ))}
            </div>

            <Field label="写作注意">
              <TextArea
                value={character.notes}
                onChange={(event) => patchCharacter({ notes: event.target.value })}
                rows={2}
                disabled={approved}
              />
            </Field>
          </div>
        )}
      </div>

      {showFeedback && !approved && (
        <div className="feedback-box">
          <Field label="重新生成人物时，请编辑注意" hint="会覆盖当前人物表">
            <TextArea
              value={feedback}
              onChange={(event) => setFeedback(event.target.value)}
              rows={3}
              placeholder="例如：反派的动机再强一点，不要只是贪财。"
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
            ? "人物表已确认。要调整人物，先重新打开。"
            : dirty
              ? "先保存修改，再确认。"
              : "至少一位主角；章纲只能引用表中人物。"}
        </div>
        <div className="stage-footer__actions">
          {approved ? (
            <Button variant="secondary" onClick={() => void actions.reopen("characters")}>
              重新打开人物
            </Button>
          ) : (
            <>
              <Button
                variant="ghost"
                loading={busy}
                disabled={!dirty || Boolean(activeJob)}
                onClick={() => void save()}
              >
                保存人物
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
                onClick={() => void actions.approve("characters")}
              >
                确认并拆章纲
              </Button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
