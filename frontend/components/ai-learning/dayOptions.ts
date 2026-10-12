/**
 * Day 切换器的选项构造：1 ~ max(当前可学 Day, 传入的当前 Day)。
 *
 * 当前可学 Day = 已通过天数 + 1。只列到这一天——更靠后的 Day 尚未解锁。
 */
export function buildDayOptions(
  maxUnlockedDay?: number,
  ...currentDays: (number | undefined)[]
): number[] {
  const studying = Math.min((maxUnlockedDay ?? 0) + 1, 25);
  const upper = Math.max(studying, ...currentDays.map((d) => d ?? 0));
  const days = new Set<number>();
  for (let d = 1; d <= upper; d += 1) days.add(d);
  for (const d of currentDays) if (d) days.add(d);
  return [...days].sort((a, b) => a - b);
}
