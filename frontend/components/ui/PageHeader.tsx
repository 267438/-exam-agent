/**
 * 页头原语：standard 模式页面的标题区（标题 + 说明 + 右侧操作）。
 *
 * 标题和说明上收到卷首（CHG-052）。这里只在卷首还没接住时自己画标题，
 * 并继续放右侧操作（筛选、新建、清空）。
 */

"use client";

import { useRegisterBand, usePageBand } from "@/components/layout/PageBand";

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
  const titleText = typeof title === "string" ? title : null;
  const subtitleText = typeof description === "string" ? description : undefined;
  const band = usePageBand();
  useRegisterBand(titleText ? { title: titleText, subtitle: subtitleText } : null);
  const lifted = Boolean(band && titleText);

  if (lifted) {
    if (!actions) return null;
    return <div className={cn("flex flex-wrap items-center justify-end gap-2", className)}>{actions}</div>;
  }

  return (
    <div className={cn("flex flex-wrap items-end justify-between gap-3", className)}>
      <div className="min-w-0">
        <h1 className="font-kai text-[28px] leading-tight font-normal tracking-wide text-ink">{title}</h1>
        {description && <p className="mt-1 text-sm text-secondary">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}
