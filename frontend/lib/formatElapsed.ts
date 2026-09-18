/** 把秒数格式化为「N 秒」或「M 分 S 秒」，给生成等待提示用。 */
export function formatElapsed(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  if (safe < 60) return `${safe} 秒`;
  const minutes = Math.floor(safe / 60);
  const rest = safe % 60;
  return rest ? `${minutes} 分 ${rest} 秒` : `${minutes} 分`;
}
