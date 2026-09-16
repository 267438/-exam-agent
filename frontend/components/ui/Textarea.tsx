/**
 * 多行输入原语：与 Input 同一套边框 / focus / disabled 表现。
 *
 * 默认 `min-h-24` 保证手写不塌陷，可用 className 覆盖高度。
 */

"use client";

import { forwardRef } from "react";

import { cn } from "./cn";

const Textarea = forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  function Textarea({ className, rows = 4, ...rest }, ref) {
    return (
      <textarea
        ref={ref}
        rows={rows}
        className={cn(
          "w-full min-h-24 resize-y rounded-md border border-line-strong bg-surface px-3 py-2 text-sm text-ink transition outline-none",
          "placeholder:text-muted",
          "focus:border-primary focus:ring-2 focus:ring-primary/20",
          "disabled:cursor-not-allowed disabled:bg-subtle disabled:text-muted",
          className,
        )}
        {...rest}
      />
    );
  },
);

export default Textarea;
