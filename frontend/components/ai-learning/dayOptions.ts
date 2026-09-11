/**
 * Day 切换器的选项构造：1 ~ max(门控上限, 传入的当前 Day)。
 *
 * 学习面板与小测面板共用同一份规则，避免两处各写一遍导致不一致。
 * 只列到门控上限——更靠后的 Day 尚未解锁，选了也没有内容。
 */
export function buildDayOptions(
  maxUnlockedDay?: number,
  ...currentDays: (number | undefined)[]
): number[] {
  const upper = Math.max(maxUnlockedDay ?? 0, ...currentDays.map((d) => d ?? 0));
  const days = new Set<number>();
  for (let d = 1; d <= upper; d += 1) days.add(d);
  for (const d of currentDays) if (d) days.add(d);
  return [...days].sort((a, b) => a - b);
}
