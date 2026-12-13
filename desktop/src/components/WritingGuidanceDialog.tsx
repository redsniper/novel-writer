import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type {
  ProjectState,
  ReferenceSample,
  WritingGuidance,
} from "../lib/types";
import { Icon } from "./Icons";
import {
  Button,
  IconButton,
  LoadingLines,
  Modal,
  TextArea,
  TextInput,
} from "./ui";

const EMPTY_GUIDANCE: WritingGuidance = {
  negative: { words: [], phrases: [], styles: [], notes: "" },
  reference_samples: [],
  updated_at: "",
  revision: 0,
};

function newSample(): ReferenceSample {
  return {
    id: "",
    scenario: "",
    text: "",
    notes: "",
    created_at: new Date().toISOString(),
  };
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "保存写作约束失败。";
}

function ListEditor({
  label,
  hint,
  values,
  placeholder,
  disabled,
  onChange,
}: {
  label: string;
  hint: string;
  values: string[];
  placeholder: string;
  disabled: boolean;
  onChange: (values: string[]) => void;
}) {
  const [input, setInput] = useState("");

  function add() {
    const value = input.trim();
    if (!value) return;
    if (!values.includes(value)) onChange([...values, value]);
    setInput("");
  }

  return (
    <div className="guidance-list">
      <div className="guidance-list__head">
        <span className="guidance-list__label">
          {label}
          <em>{hint}</em>
        </span>
        <span className="guidance-list__count">{values.length}</span>
      </div>
      {values.length > 0 && (
        <div className="guidance-chips">
          {values.map((value) => (
            <span className="guidance-chip" key={value}>
              <span>{value}</span>
              <button
                type="button"
                aria-label={`移除「${value}」`}
                disabled={disabled}
                onClick={() => onChange(values.filter((item) => item !== value))}
              >
                <Icon name="close" size={11} />
              </button>
            </span>
          ))}
        </div>
      )}
      <div className="guidance-list__add">
        <TextInput
          value={input}
          disabled={disabled}
          maxLength={240}
          placeholder={placeholder}
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              event.preventDefault();
              add();
            }
          }}
        />
        <Button
          type="button"
          size="sm"
          variant="secondary"
          disabled={disabled || !input.trim()}
          onClick={add}
        >
          添加
        </Button>
      </div>
    </div>
  );
}

function SampleEditor({
  sample,
  index,
  disabled,
  onChange,
  onRemove,
}: {
  sample: ReferenceSample;
  index: number;
  disabled: boolean;
  onChange: (sample: ReferenceSample) => void;
  onRemove: () => void;
}) {
  return (
    <div className="guidance-sample">
      <div className="guidance-sample__head">
        <span className="guidance-sample__num">
          {String(index + 1).padStart(2, "0")}
        </span>
        <TextInput
          value={sample.scenario}
          disabled={disabled}
          maxLength={80}
          placeholder="适用场景，如：雨中告别、双人对峙"
          onChange={(event) =>
            onChange({ ...sample, scenario: event.target.value })
          }
        />
        <IconButton
          label="删除这段样本"
          disabled={disabled}
          onClick={onRemove}
        >
          <Icon name="trash" size={15} />
        </IconButton>
      </div>
      <TextArea
        value={sample.text}
        rows={5}
        disabled={disabled}
        maxLength={8000}
        placeholder="粘贴一段你希望参考的写法。正文只在写作本章时作为手法参考，不会照抄。"
        onChange={(event) => onChange({ ...sample, text: event.target.value })}
      />
      <TextInput
        value={sample.notes}
        disabled={disabled}
        maxLength={800}
        placeholder="希望借鉴什么？例如：短句、留白、只写动作不写心理（可选）"
        onChange={(event) => onChange({ ...sample, notes: event.target.value })}
      />
    </div>
  );
}

function prepareGuidance(guidance: WritingGuidance): WritingGuidance {
  return {
    ...guidance,
    negative: {
      words: guidance.negative.words.map((item) => item.trim()).filter(Boolean),
      phrases: guidance.negative.phrases
        .map((item) => item.trim())
        .filter(Boolean),
      styles: guidance.negative.styles
        .map((item) => item.trim())
        .filter(Boolean),
      notes: guidance.negative.notes.trim(),
    },
    reference_samples: guidance.reference_samples
      .filter(
        (sample) =>
          sample.scenario.trim() || sample.text.trim() || sample.notes.trim(),
      )
      .map((sample) => ({
        ...sample,
        scenario: sample.scenario.trim(),
        text: sample.text.trim(),
        notes: sample.notes.trim(),
      })),
  };
}

export function WritingGuidanceDialog({
  open,
  session,
  blocked,
  onClose,
  onSaved,
  notify,
}: {
  open: boolean;
  session: ProjectState;
  blocked: boolean;
  onClose: () => void;
  onSaved: (state: ProjectState) => void;
  notify: (message: string, tone?: "info" | "error" | "success") => void;
}) {
  const [guidance, setGuidance] = useState<WritingGuidance>(EMPTY_GUIDANCE);
  const [baseline, setBaseline] = useState("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setLoadError("");
    api
      .getGuidance(session.id)
      .then((value) => {
        if (cancelled) return;
        setGuidance(value);
        setBaseline(JSON.stringify(value));
      })
      .catch((error) => {
        if (!cancelled) setLoadError(errorMessage(error));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, session.id, reloadKey]);

  const dirty = !loading && JSON.stringify(guidance) !== baseline;
  const disabled = blocked || loading || saving;
  const prepared = prepareGuidance(guidance);
  const negativeCount =
    prepared.negative.words.length +
    prepared.negative.phrases.length +
    prepared.negative.styles.length;
  const activeCount = negativeCount + prepared.reference_samples.length;

  function close() {
    if (saving) return;
    if (dirty && !window.confirm("写作约束还有未保存的修改，确定关闭吗？")) return;
    onClose();
  }

  function updateNegative(patch: Partial<WritingGuidance["negative"]>) {
    setGuidance((current) => ({
      ...current,
      negative: { ...current.negative, ...patch },
    }));
  }

  function updateSample(index: number, sample: ReferenceSample) {
    setGuidance((current) => ({
      ...current,
      reference_samples: current.reference_samples.map((item, position) =>
        position === index ? sample : item,
      ),
    }));
  }

  function removeSample(index: number) {
    setGuidance((current) => ({
      ...current,
      reference_samples: current.reference_samples.filter(
        (_, position) => position !== index,
      ),
    }));
  }

  async function save() {
    const prepared = prepareGuidance(guidance);
    for (const [index, sample] of prepared.reference_samples.entries()) {
      if (!sample.scenario) {
        notify(`第 ${index + 1} 段参考样本缺少适用场景。`, "error");
        return;
      }
      if (!sample.text) {
        notify(`场景「${sample.scenario}」还没有样本正文。`, "error");
        return;
      }
      if (sample.text.length < 10) {
        notify(`场景「${sample.scenario}」的样本太短，至少写一两句。`, "error");
        return;
      }
    }
    const seen = new Set<string>();
    for (const sample of prepared.reference_samples) {
      const key = sample.scenario.toLocaleLowerCase();
      if (seen.has(key)) {
        notify(`场景「${sample.scenario}」出现了两次，请合并成一段。`, "error");
        return;
      }
      seen.add(key);
    }
    setSaving(true);
    try {
      const result = await api.saveGuidance(session.id, prepared);
      onSaved(result.state);
      setGuidance(result.guidance);
      setBaseline(JSON.stringify(result.guidance));
      notify(
        activeCount > 0
          ? "写作约束已保存，下一次写作会带上这些条目。"
          : "写作约束已清空。",
        "success",
      );
      onClose();
    } catch (error) {
      notify(errorMessage(error), "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      title="写作约束"
      eyebrow="OPTIONAL · GUIDANCE"
      onClose={close}
      wide
      footer={
        <>
          <span className="modal-foot-note">
            {blocked
              ? "有任务正在生成，完成或取消后再修改。"
              : dirty
                ? "有未保存的修改。"
                : activeCount > 0
                  ? `当前 ${activeCount} 条约束生效。`
                  : "两项都可留空；留空即不启用。"}
          </span>
          <Button variant="ghost" onClick={close} disabled={saving}>
            取消
          </Button>
          <Button
            variant="seal"
            loading={saving}
            disabled={disabled || !dirty}
            icon={<span className="brush-mark">存</span>}
            onClick={() => void save()}
          >
            保存约束
          </Button>
        </>
      }
    >
      {loading ? (
        <LoadingLines label="正在读取写作约束" />
      ) : loadError ? (
        <div className="guidance-load-error">
          <strong>没能读取写作约束</strong>
          <span>{loadError}</span>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setReloadKey((value) => value + 1)}
          >
            重试
          </Button>
        </div>
      ) : (
        <div className="guidance-dialog">
          <p className="guidance-dialog__lead">
            下面两项都是可选的项目级设置。负向清单会写进每一章的写作提示，
            并在生成后检查禁用词与短语；参考样本只在写正文时作为手法参考，
            不会照抄。留空时完全不影响创作流程。
          </p>

          <section className="guidance-section">
            <div className="guidance-section__head">
              <div>
                <span className="eyebrow">NEGATIVE LIST</span>
                <h3>负向清单</h3>
              </div>
              <p>明确不许出现的东西。宁可少写几条，也不要和故事设定自相矛盾。</p>
            </div>
            <div className="guidance-section__body">
              <ListEditor
                label="禁用词"
                hint="精确字面匹配，出现时会被标出"
                values={guidance.negative.words}
                placeholder="例如：不禁、仿佛、深深地"
                disabled={disabled}
                onChange={(words) => updateNegative({ words })}
              />
              <ListEditor
                label="禁用短语 / 句式"
                hint="整句或固定搭配"
                values={guidance.negative.phrases}
                placeholder="例如：空气仿佛凝固、命运的齿轮开始转动"
                disabled={disabled}
                onChange={(phrases) => updateNegative({ phrases })}
              />
              <ListEditor
                label="禁止的写法与风格"
                hint="用自然语言描述，由作者遵守"
                values={guidance.negative.styles}
                placeholder="例如：不要用天气隐喻人物命运；避免解释性旁白"
                disabled={disabled}
                onChange={(styles) => updateNegative({ styles })}
              />
              <label className="guidance-notes">
                <span>补充说明（可选）</span>
                <TextArea
                  value={guidance.negative.notes}
                  rows={3}
                  disabled={disabled}
                  maxLength={2000}
                  placeholder="例外、边界或更细的说明。例如：人物原话中的方言词不在此列。"
                  onChange={(event) =>
                    updateNegative({ notes: event.target.value })
                  }
                />
              </label>
            </div>
          </section>

          <section className="guidance-section">
            <div className="guidance-section__head">
              <div>
                <span className="eyebrow">REFERENCE SAMPLES</span>
                <h3>场景参考样本</h3>
              </div>
              <p>
                每段样本对应一个具体场景。写正文时会按本章大纲挑选最相关的至多两段
                （没有明显匹配时取前两段），只借鉴节奏、视角和细节处理。
              </p>
            </div>
            <div className="guidance-section__body">
              {guidance.reference_samples.length === 0 && (
                <div className="guidance-empty">
                  还没有参考样本。可以粘贴一段你自己写的、或想学习的场景文字。
                </div>
              )}
              {guidance.reference_samples.map((sample, index) => (
                <SampleEditor
                  key={`${sample.id || "new"}-${index}`}
                  sample={sample}
                  index={index}
                  disabled={disabled}
                  onChange={(next) => updateSample(index, next)}
                  onRemove={() => removeSample(index)}
                />
              ))}
              <Button
                type="button"
                size="sm"
                variant="secondary"
                icon={<Icon name="plus" size={14} />}
                disabled={
                  disabled || guidance.reference_samples.length >= 12
                }
                onClick={() =>
                  setGuidance((current) => ({
                    ...current,
                    reference_samples: [
                      ...current.reference_samples,
                      newSample(),
                    ],
                  }))
                }
              >
                添加参考样本
              </Button>
            </div>
          </section>
        </div>
      )}
    </Modal>
  );
}
