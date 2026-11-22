import { useEffect, useRef, useState } from "react";
import type { ChatMessage, JobRecord, ProjectState, Question, StageName } from "../lib/types";
import { cx, relativeDate } from "../lib/format";
import { STAGES } from "../lib/types";
import { Icon } from "./Icons";
import { Badge, Button, IconButton, Seal } from "./ui";

const QUICK_PROMPTS: Record<StageName, string[]> = {
  ideas: ["帮我把世界背景问清楚", "这个构想最薄弱的冲突在哪？", "六章和十二章节拍会有什么不同？"],
  overview: ["这个结局是不是太满了？", "怎样让主角的动机更具体？", "把风格再压冷一些。"],
  characters: ["反派的行为逻辑够不够强？", "谁最适合承担背叛？", "给我一个更有张力的关系。"],
  outline: ["第二幕是不是推进太慢？", "这条伏笔会不会太早暴露？", "检查一下人物动机是否自洽。"],
  chapters: ["这一章的开头怎么更快进入场景？", "结尾的翻页动力够吗？", "对白是不是太书面了？"],
  proofread: ["优先修连续性还是文字？", "这章的节奏哪里可以再紧？", "保留这个结尾，不要改情节。"],
  publish: ["帮我写一段作者简介。", "这版结局适合什么样的书名？", "导出前还需要检查什么？"],
};

export function ChatPanel({
  session,
  messages,
  activeJob,
  streamText,
  stage,
  busy,
  onSend,
  onCancel,
  onClose,
}: {
  session: ProjectState;
  messages: ChatMessage[];
  activeJob: JobRecord | null;
  streamText: string;
  stage: StageName;
  busy: boolean;
  onSend: (text: string) => Promise<boolean>;
  onCancel: () => void;
  onClose: () => void;
}) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const running = activeJob?.status === "queued" || activeJob?.status === "running";
  const stageMeta = STAGES.find((item) => item.key === stage);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, streamText, activeJob?.message, activeJob?.status]);

  useEffect(() => {
    setText("");
  }, [session.id]);

  async function submit(value?: string) {
    const content = (value ?? text).trim();
    if (!content || sending || running) return;
    setSending(true);
    try {
      const ok = await onSend(content);
      if (ok) setText("");
    } finally {
      setSending(false);
    }
  }

  function answer(question: Question, option: string) {
    void submit(`关于「${question.header}」：${option}`);
  }

  return (
    <aside className="chat-panel">
      <div className="chat-panel__head">
        <div className="chat-title">
          <Seal char="谈" size="sm" />
          <div>
            <h2>创作搭档</h2>
            <p>{stageMeta?.label}阶段 · 只谈眼前这一步</p>
          </div>
        </div>
        <IconButton label="收起对话" onClick={onClose}>
          <Icon name="close" size={16} />
        </IconButton>
      </div>

      <div className="chat-body" ref={bodyRef}>
        {messages.length === 0 && !streamText && (
          <div className="chat-empty">
            <p>
              我会和你一起把这一步想清楚。先说说你的顾虑，或者从下面挑一个问题。
            </p>
            <div className="quick-list">
              {QUICK_PROMPTS[stage].map((prompt) => (
                <button key={prompt} onClick={() => void submit(prompt)} disabled={running}>
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((message) => (
          <article
            key={message.id}
            className={cx("chat-msg", `chat-msg--${message.role}`)}
          >
            {message.role === "assistant" && <Seal char="编" size="sm" muted />}
            <div className="chat-msg__content">
              <div className="chat-msg__meta">
                <span>{message.role === "user" ? "你" : "编辑"}</span>
                <span>{relativeDate(message.created_at)}</span>
              </div>
              <p className="chat-msg__text">{message.content}</p>
              {message.questions?.length > 0 && (
                <div className="question-stack">
                  {message.questions.map((question) => (
                    <div className="question-card" key={question.id || question.question}>
                      <div className="question-card__head">
                        <Badge tone="red">{question.header || "需要你定"}</Badge>
                        {question.multiple && <span className="question-card__multi">可多选</span>}
                      </div>
                      <p className="question-card__q">{question.question}</p>
                      {question.context && (
                        <p className="question-card__context">{question.context}</p>
                      )}
                      {question.options.length > 0 && (
                        <div className="question-options">
                          {question.options.map((option) => (
                            <button
                              key={option.label}
                              onClick={() => answer(question, option.label)}
                              disabled={running}
                              title={option.description}
                            >
                              <strong>{option.label}</strong>
                              {option.description && <span>{option.description}</span>}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </article>
        ))}

        {running && (
          <div className="chat-job">
            <div className="chat-job__top">
              <span className="chat-job__pulse" />
              <span>{activeJob?.message || "正在想…"}</span>
              <em>{activeJob?.title}</em>
            </div>
            <div className="chat-job__track">
              <span style={{ width: `${Math.max(4, activeJob?.progress || 6)}%` }} />
            </div>
            {activeJob?.kind === "chat" && streamText && (
              <p className="chat-job__stream">{streamText}</p>
            )}
          </div>
        )}

        {!running && streamText && <p className="chat-job__stream chat-job__stream--final">{streamText}</p>}
        <div ref={endRef} />
      </div>

      <div className="chat-compose">
        <div className="quick-prompts">
          {QUICK_PROMPTS[stage].slice(0, 2).map((prompt) => (
            <button key={prompt} onClick={() => void submit(prompt)} disabled={running}>
              {prompt}
            </button>
          ))}
        </div>
        <div className="compose-box">
          <textarea
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                void submit();
              }
            }}
            placeholder={running ? "等这一笔落下…" : "和编辑说说你的想法…"}
            rows={3}
            disabled={sending}
          />
          <div className="compose-box__foot">
            <span>Enter 发送 · Shift+Enter 换行</span>
            <div className="compose-box__actions">
              {running && (
                <Button variant="ghost" size="sm" icon={<Icon name="stop" size={14} />} onClick={onCancel}>
                  停下
                </Button>
              )}
              <Button
                size="sm"
                loading={sending}
                disabled={running || !text.trim()}
                icon={<Icon name="send" size={14} />}
                onClick={() => void submit()}
              >
                发送
              </Button>
            </div>
          </div>
        </div>
        <p className="compose-note">对话不会自动改动稿件；改动由你按下保存或重新生成。</p>
      </div>
    </aside>
  );
}
