/**
 * 输入框原语：统一边框、focus（primary ring）与 disabled 表现。
 *
 * 只做样式统一，不接管标签与校验文案——`<label>` 留在调用方，
 * 便于同字段搭配提示文字（如「至少 8 位，含字母与数字」）。
 */

"use client";

import { forwardRef } from "react";

import { cn } from "./cn";

const Input = forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, ...rest }, ref) {
    return (
      <input
        ref={ref}
        className={cn(
          "min-h-11 w-full rounded-md border border-line-strong bg-surface px-3 py-2 text-base text-ink transition outline-none sm:text-sm",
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

export default Input;
