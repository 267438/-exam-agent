/**
 * 通用确认弹框：课程推进、重新生成等「需要用户明确确认」的动作使用。
 *
 * 点遮罩 / 按 Esc 视为取消；Tab 在弹窗内循环，关闭后把焦点还给触发按钮。
 * 普通动作默认聚焦确认；危险动作默认聚焦取消，减少误操作。
 * 视觉对齐 token：遮罩用 `bg-ink/40`，面板为浮层故用 `shadow-sm`
 * （设计规范中阴影只给弹窗/下拉这类浮层，内容分层一律用边框）。
 */

"use client";

import { useEffect, useRef } from "react";

import Button from "./Button";

export default function ConfirmModal({
  open,
  title,
  children,
  confirmText = "确认",
  cancelText = "取消",
  onConfirm,
  onCancel,
  confirmVariant = "primary",
  loading = false,
}: {
  open: boolean;
  title: string;
  children?: React.ReactNode;
  confirmText?: string;
  cancelText?: string;
  onConfirm: () => void;
  onCancel: () => void;
  /** 破坏性动作（如重新生成、删除）传 danger */
  confirmVariant?: "primary" | "danger";
  /** 确认后的进行中状态：禁用按钮并显示 Spinner */
  loading?: boolean;
}) {
  const confirmRef = useRef<HTMLButtonElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const previousActiveElement = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    (confirmVariant === "danger" ? cancelRef : confirmRef).current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onCancel();
        return;
      }
      if (e.key !== "Tab") return;
      const root = dialogRef.current;
      if (!root) return;
      const focusable = Array.from(
        root.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((el) => !el.hasAttribute("disabled") && el.tabIndex !== -1);
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previousOverflow;
      if (previousActiveElement?.isConnected) previousActiveElement.focus();
    };
  }, [open, onCancel, confirmVariant]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
      onClick={onCancel}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="w-full max-w-md rounded-lg border border-line bg-surface p-5 shadow-sm"
        onClick={(e) => e.stopPropagation()}
      >
        <h3 className="text-base font-semibold text-ink">{title}</h3>
        {children && <div className="mt-2 text-sm text-secondary">{children}</div>}
        <div className="mt-5 flex justify-end gap-2">
          <Button ref={cancelRef} variant="secondary" onClick={onCancel} disabled={loading}>
            {cancelText}
          </Button>
          <Button ref={confirmRef} variant={confirmVariant} onClick={onConfirm} loading={loading}>
            {confirmText}
          </Button>
        </div>
      </div>
    </div>
  );
}
