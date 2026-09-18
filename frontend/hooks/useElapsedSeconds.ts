"use client";

import { useEffect, useState } from "react";

/**
 * 当 `active` 为真时从 0 开始累计秒数；变假时归零。
 * 用于生成/轮询等待提示，不依赖后端时间戳。
 */
export function useElapsedSeconds(active: boolean): number {
  const [elapsed, setElapsed] = useState(0);

  useEffect(() => {
    if (!active) {
      setElapsed(0);
      return;
    }
    const startedAt = Date.now();
    setElapsed(0);
    const timer = window.setInterval(() => {
      setElapsed(Math.floor((Date.now() - startedAt) / 1000));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [active]);

  return elapsed;
}
