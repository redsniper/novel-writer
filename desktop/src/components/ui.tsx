import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  TextareaHTMLAttributes,
} from "react";
import type { StageStatus } from "../lib/types";
import { STAGE_STATUS_LABELS, cx } from "../lib/format";
import { Icon } from "./Icons";

export function Seal({
  char = "砚",
  size = "md",
  muted = false,
}: {
  char?: string;
  size?: "sm" | "md" | "lg";
  muted?: boolean;
}) {
  return (
    <span className={cx("seal", `seal--${size}`, muted && "seal--muted")} aria-hidden="true">
      {char}
    </span>
  );
}

export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  icon,
  children,
  className,
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger" | "seal";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  icon?: ReactNode;
}) {
  return (
    <button
      className={cx("btn", `btn--${variant}`, `btn--${size}`, className)}
      disabled={disabled || loading}
      {...rest}
    >
      {loading ? <span className="btn__spinner" aria-hidden="true" /> : icon}
      <span>{children}</span>
    </button>
  );
}

export function IconButton({
  label,
  children,
  className,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button className={cx("icon-btn", className)} aria-label={label} title={label} {...rest}>
      {children}
    </button>
  );
}

export function StatusDot({ status }: { status: StageStatus }) {
  return <span className={cx("status-dot", `status-dot--${status}`)} aria-label={STAGE_STATUS_LABELS[status]} />;
}

export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "red" | "green" | "gold";
}) {
  return <span className={cx("badge", `badge--${tone}`)}>{children}</span>;
}

export function SectionTitle({
  eyebrow,
  title,
  aside,
}: {
  eyebrow?: string;
  title: string;
  aside?: ReactNode;
}) {
  return (
    <div className="section-title">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h2>{title}</h2>
      </div>
      {aside && <div className="section-title__aside">{aside}</div>}
    </div>
  );
}

export function Field({
  label,
  hint,
  children,
  className,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <label className={cx("field", className)}>
      <span className="field__label">
        {label}
        {hint && <em>{hint}</em>}
      </span>
      {children}
    </label>
  );
}

export function TextInput(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input className="text-input" {...props} />;
}

export function TextArea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className="text-area" {...props} />;
}

export function TagInput({
  value,
  onChange,
  placeholder,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
}) {
  return (
    <input
      className="text-input tag-input"
      value={value}
      onChange={(event) => onChange(event.target.value)}
      placeholder={placeholder || "用逗号分隔"}
    />
  );
}

export function Modal({
  open,
  title,
  eyebrow,
  onClose,
  children,
  footer,
  wide = false,
}: {
  open: boolean;
  title: string;
  eyebrow?: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  if (!open) return null;
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={onClose}>
      <div
        className={cx("modal", wide && "modal--wide")}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="modal__head">
          <div>
            {eyebrow && <div className="eyebrow">{eyebrow}</div>}
            <h2>{title}</h2>
          </div>
          <IconButton label="关闭" onClick={onClose}>
            <Icon name="close" />
          </IconButton>
        </div>
        <div className="modal__body">{children}</div>
        {footer && <div className="modal__foot">{footer}</div>}
      </div>
    </div>
  );
}

export function EmptyState({
  seal = "稿",
  title,
  description,
  action,
}: {
  seal?: string;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <Seal char={seal} size="lg" muted />
      <h3>{title}</h3>
      <p>{description}</p>
      {action}
    </div>
  );
}

export function ProgressBar({
  value,
  label,
}: {
  value: number;
  label?: string;
}) {
  const bounded = Math.max(0, Math.min(100, value || 0));
  return (
    <div className="progress" aria-label={label || "进度"}>
      <div className="progress__track">
        <div className="progress__fill" style={{ width: `${bounded}%` }} />
      </div>
      {label && <span className="progress__label">{label}</span>}
    </div>
  );
}

export function LoadingLines({ label = "正在整理稿纸" }: { label?: string }) {
  return (
    <div className="loading-lines" role="status" aria-live="polite">
      <div className="loading-lines__ink">
        <span />
        <span />
        <span />
      </div>
      <p>{label}</p>
    </div>
  );
}

export function Toast({
  message,
  tone = "info",
  onClose,
}: {
  message: string;
  tone?: "info" | "error" | "success";
  onClose: () => void;
}) {
  return (
    <div className={cx("toast", `toast--${tone}`)} role="status">
      <span>{message}</span>
      <button onClick={onClose} aria-label="关闭提示">
        <Icon name="close" size={14} />
      </button>
    </div>
  );
}
