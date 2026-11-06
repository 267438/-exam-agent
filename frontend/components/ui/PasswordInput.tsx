/**
 * 密码输入框：保留 Input 的统一外观，并提供不依赖第三方图标的可见性切换。
 * 切换按钮有独立可读名称，不会参与表单提交。
 */

"use client";

import { useState } from "react";

import { cn } from "./cn";
import Input from "./Input";

export type PasswordInputProps = Omit<
  React.InputHTMLAttributes<HTMLInputElement>,
  "type"
>;

export default function PasswordInput({ className, ...rest }: PasswordInputProps) {
  const [visible, setVisible] = useState(false);

  return (
    <div className="relative">
      <Input
        {...rest}
        type={visible ? "text" : "password"}
        className={cn("pr-12", className)}
      />
      <button
        type="button"
        aria-label={visible ? "隐藏密码" : "显示密码"}
        aria-pressed={visible}
        title={visible ? "隐藏密码" : "显示密码"}
        onClick={() => setVisible((value) => !value)}
        className="absolute right-1 top-1/2 grid h-10 w-10 -translate-y-1/2 place-items-center rounded-md text-secondary transition-colors hover:bg-hover hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
      >
        <svg
          aria-hidden="true"
          width="19"
          height="19"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.7"
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          {visible ? (
            <>
              <path d="M3 3l18 18" />
              <path d="M10.6 10.6a2 2 0 0 0 2.8 2.8" />
              <path d="M9.4 5.2A10.8 10.8 0 0 1 12 5c5.4 0 9 6 9 6a17.4 17.4 0 0 1-2.1 2.8M6.2 6.2C3.8 7.8 3 11 3 11s3.6 6 9 6a9.8 9.8 0 0 0 4-.8" />
            </>
          ) : (
            <>
              <path d="M3 11s3.6-6 9-6 9 6 9 6-3.6 6-9 6-9-6-9-6Z" />
              <circle cx="12" cy="11" r="2.5" />
            </>
          )}
        </svg>
      </button>
    </div>
  );
}
