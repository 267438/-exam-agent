/**
 * 将资料锚点格式化为用户可读短文案。
 *
 * 只识别真实锚点 `material:{material_id}:{seq}`（ADR D29），
 * 不在前端发明第二套标识。非法或未来格式原样返回。
 */

const MATERIAL_REF = /^material:(\d+):(\d+)$/;

export function formatMaterialRef(ref: string): string {
  const match = MATERIAL_REF.exec(ref);
  if (!match) return ref;
  return `资料 ${match[1]} · 第 ${match[2]} 块`;
}
