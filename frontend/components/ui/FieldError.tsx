/**
 * 表单错误提示原语：登录 / 注册 / 新建课程等表单的统一错误样式。
 *
 * 空值时返回 null，调用方可以直接 `<FieldError>{error}</FieldError>`，
 * 不必自己写条件渲染。
 */

import { cn } from "./cn";

export default function FieldError({
  children,
  className,
  id,
}: {
  /** 错误文案；为空则不渲染 */
  children?: React.ReactNode;
  className?: string;
  /** 供关联输入框的 aria-describedby 使用 */
  id?: string;
}) {
  if (!children) return null;
  return (
    <p
      id={id}
      role="alert"
      className={cn(
        "rounded-md border border-danger-border bg-danger-subtle px-3 py-2 text-sm text-danger-strong",
        className,
      )}
    >
      {children}
    </p>
  );
}
