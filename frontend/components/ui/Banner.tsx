/**
 * 横幅原语：页面级提示（加载失败、生成完成、门控提示等）。
 *
 * 色彩纪律（CHG-031 升格）：**提示类横幅一律中性灰**（默认 `neutral`）；
 * `success` / `danger` 只用于真实的状态结果（判分通过、请求失败），
 * `info` 用于需要引导用户注意的说明性内容。
 *
 * `onDismiss` 传了才渲染右上角关闭按钮。
 */

import { cn } from "./cn";

const TONES = {
  neutral: "border-line bg-subtle text-secondary",
  info: "border-primary-subtle bg-primary-subtle text-primary",
  success: "border-success-border bg-success-subtle text-success-strong",
  danger: "border-danger-border bg-danger-subtle text-danger-strong",
} as const;

export default function Banner({
  tone = "neutral",
  children,
  onDismiss,
  className,
}: {
  /** 语义色调，默认中性（提示类横幅的默认值） */
  tone?: keyof typeof TONES;
  children: React.ReactNode;
  /** 传入后显示「关闭」按钮 */
  onDismiss?: () => void;
  className?: string;
}) {
  return (
    <div
      // role=alert 只在错误时需要被读屏打断，中性提示用 status 更合适
      role={tone === "danger" ? "alert" : "status"}
      className={cn(
        "flex items-start justify-between gap-3 rounded-lg border px-4 py-3 text-sm",
        TONES[tone],
        className,
      )}
    >
      <div className="min-w-0">{children}</div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="关闭提示"
          className="-mr-2 -mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-md leading-none transition-colors hover:bg-surface/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
        >
          ×
        </button>
      )}
    </div>
  );
}
