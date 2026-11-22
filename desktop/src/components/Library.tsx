import { useState } from "react";
import type { AppConfig, ProjectSummary } from "../lib/types";
import { STAGES } from "../lib/types";
import { relativeDate, formatNumber } from "../lib/format";
import { api, bridgeInfo } from "../lib/api";
import { Icon } from "./Icons";
import { Badge, Button, Modal, Seal } from "./ui";

export function Library({
  config,
  sessions,
  onOpen,
  onNew,
  onRefresh,
  notify,
}: {
  config: AppConfig | null;
  sessions: ProjectSummary[];
  onOpen: (id: string) => void;
  onNew: () => void;
  onRefresh: () => void;
  notify: (message: string, tone?: "info" | "error" | "success") => void;
}) {
  const [about, setAbout] = useState(false);
  const [deleting, setDeleting] = useState<ProjectSummary | null>(null);
  const [busy, setBusy] = useState(false);

  async function removeProject() {
    if (!deleting) return;
    setBusy(true);
    try {
      await api.deleteSession(deleting.id);
      notify("项目已从书桌移除。", "success");
      setDeleting(null);
      onRefresh();
    } catch (error) {
      notify(error instanceof Error ? error.message : "删除失败。", "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="library-shell">
      <div className="titlebar">
        <div className="titlebar__brand">
          <span className="titlebar__seal">砚</span>
          <span>砚边 · Novel Writer</span>
        </div>
        <div className="titlebar__meta">
          {config?.fake_llm ? <Badge tone="gold">演示模式</Badge> : <Badge tone="green">本地运行</Badge>}
          <button className="text-link" onClick={() => setAbout(true)}>
            设置
          </button>
        </div>
      </div>

      <main className="library">
        {!config?.fake_llm && config && !config.key.available && (
          <div className="setup-banner">
            <strong>还没有找到 DeepSeek API Key</strong>
            <span>
              设置 <code>DEEPSEEK_API_KEY</code>，或把 key 放到
              <code> ~/.deepseek-api-key.txt</code>，然后重启应用。凭据不会写入项目。
            </span>
            <button className="text-link" onClick={() => setAbout(true)}>查看设置</button>
          </div>
        )}
        <section className="library-hero">
          <div className="hero-copy">
            <div className="eyebrow">A DESK FOR LONG STORIES</div>
            <h1>
              把一部长篇，
              <br />
              <em>从一念写到付梓。</em>
            </h1>
            <p className="hero-lede">
              和一位懂结构的创作搭档，从模糊的念头开始，逐幕搭起故事、人物与伏笔。
              每一阶段都由你确认，最后收束成一本可以带走的书。
            </p>
            <div className="hero-actions">
              <Button size="lg" icon={<Icon name="plus" />} onClick={onNew}>
                新建长篇
              </Button>
              {sessions.length > 0 && (
                <Button
                  size="lg"
                  variant="ghost"
                  icon={<Icon name="book" />}
                  onClick={() => onOpen(sessions[0].id)}
                >
                  继续上次
                </Button>
              )}
            </div>
            <div className="hero-footnote">
              <span>本地存储</span>
              <span className="hero-footnote__dot" />
              <span>逐阶段确认</span>
              <span className="hero-footnote__dot" />
              <span>TXT · PDF · EPUB</span>
            </div>
          </div>
          <div className="hero-object" aria-hidden="true">
            <div className="paper-stack paper-stack--back" />
            <div className="paper-stack paper-stack--mid" />
            <div className="paper-stack paper-stack--front">
              <div className="paper-stack__rule" />
              <div className="paper-stack__vertical">故事是从一句话开始的</div>
              <div className="paper-stack__stamp">
                <Seal char="稿" size="lg" />
              </div>
              <div className="paper-stack__lines">
                <span />
                <span />
                <span />
                <span />
                <span />
              </div>
            </div>
          </div>
        </section>

        <section className="shelf">
          <div className="shelf__head">
            <div>
              <div className="eyebrow">YOUR DESK</div>
              <h2>书桌</h2>
            </div>
            <div className="shelf__count">
              {sessions.length} 部作品
              <button className="icon-btn" onClick={onRefresh} title="刷新书架" aria-label="刷新书架">
                <Icon name="refresh" size={16} />
              </button>
            </div>
          </div>

          {sessions.length === 0 ? (
            <div className="shelf-empty">
              <div className="shelf-empty__lines">
                <span />
                <span />
                <span />
              </div>
              <div>
                <h3>书桌上还空着</h3>
                <p>写下一句你一直想写的话。剩下的，我们一阶段一阶段来。</p>
                <Button variant="secondary" icon={<Icon name="plus" />} onClick={onNew}>
                  写下第一个念头
                </Button>
              </div>
            </div>
          ) : (
            <div className="shelf-grid">
              {sessions.map((project, index) => {
                const stage = STAGES.find((item) => item.key === project.stage);
                const progress = Math.round(
                  (STAGES.findIndex((item) => item.key === project.stage) / (STAGES.length - 1)) * 100,
                );
                return (
                  <article
                    key={project.id}
                    className="book-card"
                    style={{ animationDelay: `${index * 55}ms` }}
                  >
                    <button className="book-card__open" onClick={() => onOpen(project.id)}>
                      <div className="book-card__spine">
                        <span>{String(index + 1).padStart(2, "0")}</span>
                      </div>
                      <div className="book-card__body">
                        <div className="book-card__top">
                          <Badge tone={project.complete ? "green" : "neutral"}>
                            {project.complete ? "已成书" : stage?.label || project.stage_label}
                          </Badge>
                          <span className="book-card__date">{relativeDate(project.updated_at)}</span>
                        </div>
                        <h3>{project.title}</h3>
                        <p className="book-card__stage">
                          {project.complete ? "全书已付梓" : `${stage?.hint} · 进行至「${stage?.label}」`}
                        </p>
                        <div className="book-card__progress">
                          <span style={{ width: `${project.complete ? 100 : Math.max(4, progress)}%` }} />
                        </div>
                        <div className="book-card__meta">
                          <span>{formatNumber(project.word_count)} 字</span>
                          <span>
                            {project.written_chapters}/{project.planned_chapters || "—"} 章
                          </span>
                          <span className="book-card__resume">
                            {project.complete ? "查看成书" : "继续写"} <Icon name="chevron" size={14} />
                          </span>
                        </div>
                      </div>
                    </button>
                    <button
                      className="book-card__delete"
                      aria-label={`删除《${project.title}》`}
                      title="删除项目"
                      onClick={() => setDeleting(project)}
                    >
                      <Icon name="trash" size={14} />
                    </button>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </main>

      <footer className="library-footer">
        <span>砚边 · 本地优先的小说创作室</span>
        <span>
          {config?.model || "deepseek-v4-pro"} · 数据存于本机
        </span>
      </footer>

      <Modal
        open={about}
        title="设置与运行状态"
        eyebrow="LOCAL FIRST"
        onClose={() => setAbout(false)}
        footer={
          <Button variant="secondary" onClick={() => setAbout(false)}>
            知道了
          </Button>
        }
      >
        <div className="settings-list">
          <div>
            <span>模型</span>
            <strong>{config?.model || "deepseek-v4-pro"}</strong>
          </div>
          <div>
            <span>模式</span>
            <strong>{config?.fake_llm ? "演示模式（不调用真实模型）" : "真实模型"}</strong>
          </div>
          <div>
            <span>API Key</span>
            <strong>
              {config?.key.available ? `已找到 · ${config.key.source}` : "未找到"}
            </strong>
          </div>
          {!config?.key.available && !config?.fake_llm && (
            <p className="settings-note">
              在终端设置 <code>DEEPSEEK_API_KEY</code>，或把 key 放入
              <code> ~/.deepseek-api-key.txt</code> 后重启应用。项目内不会保存任何凭据。
            </p>
          )}
          <div>
            <span>数据目录</span>
            <strong className="mono">{config?.data_dir || ".temp/sessions"}</strong>
          </div>
          <div>
            <span>版本</span>
            <strong>{config?.app_version || "0.1.0"}</strong>
          </div>
        </div>
        <div className="settings-actions">
          <Button
            variant="ghost"
            icon={<Icon name="folder" />}
            onClick={async () => {
              if (bridgeInfo) await bridgeInfo.openDataDir();
              else notify("在桌面应用中可以打开数据目录。");
            }}
          >
            打开数据目录
          </Button>
        </div>
      </Modal>

      <Modal
        open={Boolean(deleting)}
        title={`删除《${deleting?.title || ""}》？`}
        eyebrow="IRREVERSIBLE"
        onClose={() => setDeleting(null)}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleting(null)}>
              取消
            </Button>
            <Button variant="danger" loading={busy} onClick={removeProject}>
              永久删除
            </Button>
          </>
        }
      >
        <p className="danger-copy">
          项目目录、正文、章纲与导出文件都会从本机删除，无法撤销。
          如果只是想重写某个阶段，请进入项目后使用「重新打开」。
        </p>
      </Modal>
    </div>
  );
}
