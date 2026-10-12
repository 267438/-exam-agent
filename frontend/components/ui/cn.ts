/**
 * 极小的 className 拼接工具（零第三方依赖）。
 *
 * 原语内部用来合并「基础样式 + 变体样式 + 调用方覆盖样式」，
 * 避免在 JSX 里写 `[...].filter(Boolean).join(" ")`。
 */
export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}
