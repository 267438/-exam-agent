/**
 * 页头原语：standard 模式页面的标题区（标题 + 说明 + 右侧操作）。
 *
 * 字号遵循规范：页标题 `text-2xl`，说明 `text-sm`。
 */

import { cn } from "./cn";

export default function PageHeader({
  title,
  description,
  actions,
  className,
}: {
  /** 页面主标题（如「错题本」） */
  title: React.ReactNode;
  /** 标题下方的一句话说明 */
  description?: React.ReactNode;
  /** 右侧操作区（按钮 / 链接） */
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-wrap items-end justify-between gap-3", className)}>
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold text-ink">{title}</h1>
        {description && <p className="mt-1 text-sm text-secondary">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}
