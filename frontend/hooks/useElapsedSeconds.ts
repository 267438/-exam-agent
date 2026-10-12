"use client";

import { useEffect, useState } from "react";

/**
 * 当 `active` 为真时从 0 开始累计秒数；变假时归零。
 * 用于生成/轮询等待提示，不依赖后端时间戳。
 *
 * 切换 active 时在渲染期重置 elapsed；interval 只在回调里更新，
 * 避免 Effect 同步 setState 与渲染期 Date.now()/ref。
 */
export function useElapsedSeconds(active: boolean): number {
  const [elapsed, setElapsed] = useState(0);
  const [tracking, setTracking] = useState(active);
  if (active !== tracking) {
    setTracking(active);
    setElapsed(0);
  }

  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => {
      setElapsed((n) => n + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [active]);

  return active ? elapsed : 0;
}
