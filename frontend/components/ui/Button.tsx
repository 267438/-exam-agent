/**
 * 按钮原语：替代 20+ 文件里手写的 50+ 处按钮 className。
 *
 * 语义内置（延续 CHG-031 的视觉层级纪律）：
 * - `primary`  实心主色，页面里**唯一**的主行动（每个视图最多一个）；
 * - `secondary` 描边中性，次要但需可见的行动；
 * - `ghost`    无底色，降权行动（取消、导航、工具按钮）；
 * - `danger`   实心红，删除等破坏性行动。
 *
 * `loading` 会同时置 disabled 并显示 Spinner，调用方不必自己拼禁用态。
 *
 * 需要「长得像按钮的链接」（`<Link>` / `<a>`）时用 `buttonClasses()` 取同一套类名，
 * 避免在页面里重复拼写按钮样式。
 */

"use client";

import { forwardRef } from "react";

import Spinner from "./Spinner";
import { cn } from "./cn";

const VARIANTS = {
  primary: "bg-primary text-white hover:bg-primary-hover",
  secondary: "border border-line-strong bg-surface text-secondary hover:bg-subtle",
  ghost: "text-secondary hover:bg-hover",
  danger: "bg-danger text-white hover:bg-danger-strong",
  /**
   * 以下两档是设计文档四档之外的补充，理由是 `cn()` 只做拼接、**不做类名冲突消解**：
   * 用 `className="text-danger"` 去覆盖 `ghost` 的 `text-secondary` 属于同组属性冲突，
   * 谁生效取决于 Tailwind 生成的顺序，不可靠。因此把这两种常见语义直接做成变体。
   */
  /** 列表行内降权的破坏性动作（删除、弃用） */
  "danger-ghost": "text-danger hover:bg-danger-subtle",
  /** 带警告意味的重写类动作（如「按审查意见修订」） */
  warning: "border border-warning-border bg-surface text-warning-strong hover:bg-warning-subtle",
} as const;

const SIZES = {
  sm: "min-h-9 px-3 py-1.5 text-xs",
  md: "min-h-11 px-4 py-2 text-sm",
} as const;

export type ButtonVariant = keyof typeof VARIANTS;
export type ButtonSize = keyof typeof SIZES;

/** 按钮的完整类名；供 `<Link>` / `<a>` 复用同一套视觉。 */
export function buttonClasses({
  variant = "primary",
  size = "md",
  className,
}: {
  variant?: ButtonVariant;
  size?: ButtonSize;
  className?: string;
} = {}): string {
  return cn(
    // 基础：行内弹性布局 + 焦点环 + 禁用态
    "inline-flex items-center justify-center gap-2 rounded-md font-medium transition-colors",
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40 focus-visible:ring-offset-2 focus-visible:ring-offset-surface",
    "disabled:cursor-not-allowed disabled:opacity-60",
    VARIANTS[variant],
    SIZES[size],
    className,
  );
}

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  /** 视觉层级，默认 primary */
  variant?: ButtonVariant;
  /** 尺寸档，默认 md */
  size?: ButtonSize;
  /** 进行中：显示 Spinner 并禁用，避免重复提交 */
  loading?: boolean;
}

const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", size = "md", loading = false, disabled, className, children, ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      // 有 loading 时强制禁用，防止重复点击（表单提交类场景）
      disabled={disabled || loading}
      className={buttonClasses({ variant, size, className })}
      {...rest}
    >
      {loading && <Spinner size="sm" />}
      {children}
    </button>
  );
});

export default Button;
