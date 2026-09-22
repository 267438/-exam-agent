/**
 * 自定义课程资料条数与字数校验（无 React 依赖）。
 *
 * 调用方必须传入「已有资料 + 本批次资料」的最终集合来校验，
 * 不得在循环里反复读旧闭包状态。
 */

export const MAX_MATERIALS = 3;
export const MAX_MATERIAL_CHARS = 80_000;
export const MAX_TOTAL_CHARS = 200_000;

export type MaterialDraft = {
  name: string;
  text: string;
};

export function validateMaterialBatch(
  existing: readonly MaterialDraft[],
  incoming: readonly MaterialDraft[],
): string | null {
  for (const item of incoming) {
    if (!item.text.trim()) {
      return item.name ? `资料「${item.name}」内容为空` : "资料内容为空";
    }
    if (item.text.length > MAX_MATERIAL_CHARS) {
      return `资料「${item.name}」超过单份上限（${MAX_MATERIAL_CHARS} 字）`;
    }
  }

  const nextCount = existing.length + incoming.length;
  if (nextCount > MAX_MATERIALS) {
    return `资料最多 ${MAX_MATERIALS} 份`;
  }

  const nextChars =
    existing.reduce((sum, item) => sum + item.text.length, 0) +
    incoming.reduce((sum, item) => sum + item.text.length, 0);
  if (nextChars > MAX_TOTAL_CHARS) {
    return `资料合计超过上限（${MAX_TOTAL_CHARS} 字）`;
  }

  return null;
}
