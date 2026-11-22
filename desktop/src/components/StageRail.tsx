import type { ProjectState, StageName } from "../lib/types";
import { STAGE_STATUS_LABELS, STAGE_NUMBERS, formatNumber, cx } from "../lib/format";
import { STAGES } from "../lib/types";
import { Icon } from "./Icons";
import { ProgressBar, StatusDot } from "./ui";

export function StageRail({
  session,
  active,
  onSelect,
  collapsed,
}: {
  session: ProjectState;
  active: StageName;
  onSelect: (stage: StageName) => void;
  collapsed?: boolean;
}) {
  const approved = STAGES.filter((stage) => session.stages[stage.key]?.status === "approved").length;
  const progress = Math.round((approved / STAGES.length) * 100);

  return (
    <aside className={cx("stage-rail", collapsed && "stage-rail--collapsed")}>
      <div className="stage-rail__head">
        <div className="eyebrow">THE SEVEN STAGES</div>
        <h2>创作进程</h2>
      </div>
      <ol className="stage-list">
        {STAGES.map((stage, index) => {
          const state = session.stages[stage.key];
          const status = state?.status || "locked";
          const isActive = active === stage.key;
          return (
            <li key={stage.key} className={cx("stage-item", isActive && "is-active")}>
              <button
                className={cx("stage-item__button", `is-${status}`)}
                onClick={() => onSelect(stage.key)}
                disabled={status === "locked"}
                aria-current={isActive ? "step" : undefined}
              >
                <span className="stage-item__marker">
                  <span className="stage-item__number">{STAGE_NUMBERS[stage.key]}</span>
                  <StatusDot status={status} />
                </span>
                <span className="stage-item__text">
                  <span className="stage-item__label">
                    {stage.label}
                    <em>{stage.english}</em>
                  </span>
                  <span className="stage-item__hint">
                    {status === "approved"
                      ? "已确认"
                      : status === "review"
                        ? "待你确认"
                        : status === "generating"
                          ? "正在写"
                          : status === "failed"
                            ? "需要重试"
                            : status === "locked"
                              ? "尚未解锁"
                              : stage.hint}
                  </span>
                </span>
                {isActive && <Icon name="chevron" size={14} className="stage-item__arrow" />}
              </button>
              {index < STAGES.length - 1 && <span className="stage-item__line" aria-hidden="true" />}
            </li>
          );
        })}
      </ol>
      <div className="stage-rail__foot">
        <ProgressBar value={progress} label={`${approved} / ${STAGES.length} 阶段`} />
        <div className="rail-stat">
          <span>{formatNumber(session.word_count)}</span>
          <em>已写字数</em>
        </div>
        <div className="rail-stat">
          <span>
            {session.written_chapters}
            <small> / {session.planned_chapters || "—"}</small>
          </span>
          <em>已完成章节</em>
        </div>
        <div className="rail-hint">
          {STAGE_STATUS_LABELS[session.stages[session.stage]?.status || "ready"]}
          <span>·</span>
          由你确认后推进
        </div>
      </div>
    </aside>
  );
}
