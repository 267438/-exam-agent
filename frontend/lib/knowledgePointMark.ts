/**
 * 练习题上的知识点标注。
 *
 * 第 N 题对应当天第 N 个知识点。标题里已经写了「知识点 N」时用标题里的序号；
 * 只有名称时按题号补上「知识点 N」。
 */
export function knowledgePointMark(
  title: string | undefined,
  index: number,
): { label: string; name: string } {
  const raw = (title ?? "").replace(/\s+/g, " ").trim();
  const matched = /^知识点\s*(\d+)\s*[：:]?\s*(.*)$/.exec(raw);
  if (matched) {
    return { label: `知识点 ${matched[1]}`, name: matched[2].trim() };
  }
  return { label: `知识点 ${index}`, name: raw };
}
