import { useState } from "react";
import type { ExportFormat } from "../../lib/types";
import { saveExportFile } from "../../lib/api";
import { formatBytes, formatDate } from "../../lib/format";
import { Button, EmptyState, Seal } from "../ui";
import { GenerationNotice, StageStateNote } from "./StageShared";
import type { StageProps } from "./types";

const FORMATS: {
  key: ExportFormat;
  mark: string;
  title: string;
  detail: string;
}[] = [
  {
    key: "epub",
    mark: "EPUB",
    title: "电子书",
    detail: "带目录与章节样式的 EPUB 3，适合手机、平板与阅读器。",
  },
  {
    key: "pdf",
    mark: "PDF",
    title: "排版书",
    detail: "A5 书页、宋体正文、目录与页码，适合打印或投稿样张。",
  },
  {
    key: "txt",
    mark: "TXT",
    title: "纯文本",
    detail: "UTF-8 纯文本，最大程度兼容，方便继续加工。",
  },
];

export function PublishStage({
  session,
  busy,
  activeJob,
  actions,
  notify,
  refresh,
  goStage,
}: StageProps) {
  const [format, setFormat] = useState<ExportFormat>("epub");
  const [saving, setSaving] = useState(false);
  const [lastSaved, setLastSaved] = useState("");
  const ready = session.stages.proofread?.status === "approved";
  const complete = session.stages.publish?.status === "approved";
  const record = session.exports.find((item) => item.format === format);

  async function exportAndSave(target: ExportFormat = format) {
    const result = await actions.exportBook(target);
    if (!result) return;
    void refresh();
    setSaving(true);
    try {
      const path = await saveExportFile(result, session.id);
      if (path) {
        setLastSaved(path);
        if (!complete) {
          await actions.approve("publish");
        } else {
          notify(`已保存到 ${path}`, "success");
        }
      }
    } catch (error) {
      notify(error instanceof Error ? error.message : "保存导出文件失败。", "error");
    } finally {
      setSaving(false);
    }
  }

  if (!ready) {
    return (
      <div className="stage-body">
        <EmptyState
          seal="印"
          title="还不能付梓"
          description="全书校对确认之后，才可以导出。先回到校对阶段，把每一章的修订收进正文。"
          action={
            <Button variant="secondary" onClick={() => goStage("proofread")}>
              去校对
            </Button>
          }
        />
      </div>
    );
  }

  return (
    <div className="stage-body publish-stage">
      {complete && (
        <div className="publish-complete">
          <Seal char="成" size="lg" />
          <div>
            <div className="eyebrow">THE MANUSCRIPT IS READY</div>
            <h2>《{session.title}》已付梓</h2>
            <p>
              {session.planned_chapters} 章 · {session.word_count.toLocaleString("zh-CN")} 字。
              你仍可以重新导出覆盖旧版本。
            </p>
          </div>
        </div>
      )}
      <StageStateNote
        status={session.stages.publish?.status || "ready"}
        approvedText="至少一种格式已经导出，项目完成。"
        reviewText="选一个格式，导出并保存到你自己的文件夹。"
      />
      <GenerationNotice job={activeJob} label="正在排版" />

      <div className="book-preview">
        <div className="book-preview__object">
          <div className="book-preview__cover">
            <span className="book-preview__seal">砚</span>
            <h3>{session.title}</h3>
            <p>{session.logline}</p>
            <em>NOVEL WRITER</em>
          </div>
          <div className="book-preview__pages" />
        </div>
        <div className="book-preview__meta">
          <div className="eyebrow">COLOPHON</div>
          <h2>付梓</h2>
          <p>
            {session.language === "zh-CN" ? "中文（简体）" : "English"} ·{" "}
            {session.planned_chapters} 章 · {session.word_count.toLocaleString("zh-CN")} 字
          </p>
          <div className="colophon-row">
            <span>阶段</span>
            <strong>{complete ? "已付梓" : "等待导出"}</strong>
          </div>
          <div className="colophon-row">
            <span>校对</span>
            <strong>已确认</strong>
          </div>
          <div className="colophon-row">
            <span>已导出</span>
            <strong>{session.exports.length} 个文件</strong>
          </div>
        </div>
      </div>

      <div className="format-grid">
        {FORMATS.map((item) => (
          <button
            key={item.key}
            className={`format-card ${format === item.key ? "is-active" : ""}`}
            onClick={() => setFormat(item.key)}
          >
            <span className="format-card__mark">{item.mark}</span>
            <span className="format-card__body">
              <strong>{item.title}</strong>
              <p>{item.detail}</p>
            </span>
            <span className="format-card__radio" aria-hidden="true" />
          </button>
        ))}
      </div>

      <div className="export-bar">
        <div>
          <strong>{record ? "这一格式已导出过" : "准备好就导出"}</strong>
          <p>
            {record
              ? `上次导出：${formatDate(record.created_at)} · ${formatBytes(record.size_bytes)}`
              : "文件会先写入项目导出目录，然后弹出保存位置。"}
          </p>
        </div>
        <Button
          size="lg"
          variant="seal"
          loading={saving || busy}
          disabled={Boolean(activeJob)}
          icon={<span className="brush-mark">印</span>}
          onClick={() => void exportAndSave()}
        >
          导出 {format.toUpperCase()} 并保存
        </Button>
      </div>

      {lastSaved && (
        <p className="saved-path">
          已保存：<span>{lastSaved}</span>
        </p>
      )}

      {session.exports.length > 0 && (
        <div className="paper-panel">
          <div className="paper-panel__head">
            <span className="eyebrow">EXPORT HISTORY</span>
            <h2>导出记录</h2>
          </div>
          <div className="export-list">
            {session.exports.map((item) => (
              <div key={`${item.format}-${item.filename}`} className="export-row">
                <span className="export-row__mark">{item.format.toUpperCase()}</span>
                <span className="export-row__name">{item.filename}</span>
                <span>{formatBytes(item.size_bytes)}</span>
                <span>{formatDate(item.created_at)}</span>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={Boolean(activeJob)}
                  onClick={() => {
                    setFormat(item.format);
                    void exportAndSave(item.format);
                  }}
                >
                  重新保存
                </Button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
