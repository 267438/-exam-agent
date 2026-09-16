/**
 * 卡片原语：容器 + 可选标题 + 可选操作区。
 *
 * 视觉规范：内容分层用**边框**不用阴影（阴影只留给浮层），
 * 因此卡片是「白底 + rounded-lg + border-line」，不加 shadow。
 *
 * `bodyClassName` 用于少数需要去掉内边距或改为分栏的调用点。
 */

import { cn } from "./cn";

export default function Card({
  title,
  actions,
  children,
  className,
  bodyClassName,
  id,
}: {
  /** 区块标题；不传则不渲染标题行 */
  title?: React.ReactNode;
  /** 标题右侧的操作区（按钮、Badge 等） */
  actions?: React.ReactNode;
  children: React.ReactNode;
  /** 覆盖卡片外框样式（如需要透明底或去掉圆角） */
  className?: string;
  /** 覆盖内容区内边距 */
  bodyClassName?: string;
  /** 需要被锚点跳转时使用 */
  id?: string;
}) {
  return (
    <section
      id={id}
      className={cn("rounded-lg border border-line bg-surface p-5", className)}
    >
      {(title || actions) && (
        <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
          {title && <h2 className="text-lg font-semibold text-ink">{title}</h2>}
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={bodyClassName}>{children}</div>
    </section>
  );
}
