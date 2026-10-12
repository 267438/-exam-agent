/**
 * 加载指示器原语：替代散落的 `animate-spin` 手写实现。
 *
 * - 用 `border-current` 取当前文字色，因此可放在任意色调的容器里；
 * - `role="status"` 让读屏软件知道这是进行中的状态。
 *
 * 无状态、无 hook，因此不加 "use client"，Server Component 也能渲染。
 */

import { cn } from "./cn";

const SIZES = {
  sm: "h-3.5 w-3.5 border-2",
  md: "h-5 w-5 border-2",
  lg: "h-8 w-8 border-[3px]",
} as const;

export default function Spinner({
  size = "sm",
  className,
  label = "加载中",
}: {
  /** 尺寸档：sm 用于按钮内联，md 用于区块，lg 用于整页居中 */
  size?: keyof typeof SIZES;
  className?: string;
  /** 读屏文案 */
  label?: string;
}) {
  return (
    <span
      role="status"
      aria-label={label}
      className={cn(
        "inline-block animate-spin rounded-full border-current border-t-transparent",
        SIZES[size],
        className,
      )}
    />
  );
}
