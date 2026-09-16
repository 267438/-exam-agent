"use client";

/**
 * 「返回首页」链接（CHG-030）：各功能页的统一回首页入口。
 *
 * - `sidebar`：侧栏导航项样式（与既有 nav 条目一致）；
 * - `icon`：收起态侧栏的图标按钮样式。
 */

import Link from "next/link";

export default function HomeLink({
  variant = "sidebar",
  className,
}: {
  variant?: "sidebar" | "icon";
  /** 覆盖侧栏项的默认样式（用于对齐各页面既有 nav 条目的留白） */
  className?: string;
}) {
  if (variant === "icon") {
    return (
      <Link
        href="/"
        title="返回首页"
        className="w-8 h-8 flex items-center justify-center rounded-lg text-gray-500 hover:bg-gray-100 transition-colors"
      >
        🏠
      </Link>
    );
  }
  return (
    <Link
      href="/"
      className={
        className ??
        "block px-3 py-1.5 text-sm rounded-lg text-gray-600 hover:bg-gray-100 transition-colors"
      }
    >
      🏠 返回首页
    </Link>
  );
}
