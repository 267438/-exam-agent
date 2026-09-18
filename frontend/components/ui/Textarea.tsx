/**
 * 多行输入原语：与 Input 同一套边框 / focus / disabled 表现。
 *
 * 默认 `min-h-24` 保证手写不塌陷。聊天输入用 `compact`
 * （`cn()` 不做冲突消解，高度类必须互斥，不能靠 className 覆盖）。
 */

"use client";

import { forwardRef } from "react";

import { cn } from "./cn";

type TextareaProps = React.TextareaHTMLAttributes<HTMLTextAreaElement> & {
  /**
   * 紧凑模式：去掉默认 `min-h-24` 与手动拉伸，给聊天输入这类自动增高场景用。
   */
  compact?: boolean;
};

const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(function Textarea(
  { className, rows = 4, compact = false, ...rest },
  ref,
) {
  return (
    <textarea
      ref={ref}
      rows={rows}
      className={cn(
        "w-full rounded-md border border-line-strong bg-surface px-3 py-2 text-sm text-ink transition outline-none",
        compact ? "min-h-0 resize-none" : "min-h-24 resize-y",
        "placeholder:text-muted",
        "focus:border-primary focus:ring-2 focus:ring-primary/20",
        "disabled:cursor-not-allowed disabled:bg-subtle disabled:text-muted",
        className,
      )}
      {...rest}
    />
  );
});

export default Textarea;
