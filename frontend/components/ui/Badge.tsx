/**
 * 徽标原语：状态与通过与否的短标签（Day 状态、课程状态、对错数等）。
 *
 * 五个色调中，`blue` / `green` / `red` / `amber` 只用于**状态语义**，
 * 不做装饰性用色；纯信息性标签用 `neutral`。
 */

import { cn } from "./cn";

const TONES = {
  neutral: "bg-subtle text-secondary border-line",
  blue: "bg-primary-subtle text-primary border-primary-subtle",
  green: "bg-success-subtle text-success-strong border-success-border",
  red: "bg-danger-subtle text-danger-strong border-danger-border",
  amber: "bg-warning-subtle text-warning-strong border-warning-border",
} as const;

export default function Badge({
  tone = "neutral",
  children,
  className,
  title,
}: {
  /** 语义色调，默认中性 */
  tone?: keyof typeof TONES;
  children: React.ReactNode;
  className?: string;
  /** 悬停提示（如完整状态名） */
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
