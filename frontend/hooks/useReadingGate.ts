"use client";

/**
 * 阅读门禁 Hook（CHG-030）：「在讲义上停留足够时长 + 滑动到底部」双条件，
 * 两个条件都满足后才解锁小测。
 *
 * - 所需时长按内容长度估算：约 300 字/分钟的阅读速度，钳制在 30s~300s；
 * - 停留计时在页面隐藏（切标签页）时暂停，防止挂机等时长；
 * - 滚动进度用「内容底部到达视口底部」判定；scroll 事件不冒泡，
 *   因此在 document 上以**捕获阶段**监听，兼容任意嵌套滚动容器
 *   （大模型学习看板的页面级滚动轴是 `main`，自定义课程看板同理）。
 *
 * 门禁是纯前端体验约束（防「不读讲义直接蒙题」），真正的学习门控仍是
 * 服务端的小测成绩，两者互不替代。
 */

import { useEffect, useRef, useState } from "react";

/** 阅读速度假设：每分钟 300 字 */
const CHARS_PER_MINUTE = 300;
/** 所需时长的上下限（秒） */
const MIN_SECONDS = 30;
const MAX_SECONDS = 300;
/** 「到达底部」的判定余量（px）：内容底部进入视口底部上方该距离即算到底 */
const BOTTOM_MARGIN_PX = 80;

export interface ReadingGateState {
  /** 所需停留秒数（按内容长度估算） */
  requiredSeconds: number;
  /** 已停留秒数（页面隐藏时暂停计时） */
  dwellSeconds: number;
  /** 停留时长条件是否已满足 */
  dwellDone: boolean;
  /** 阅读滚动进度 0~1 */
  scrollProgress: number;
  /** 是否已滑动到内容底部 */
  reachedBottom: boolean;
  /** 双条件均满足（或未启用门禁） */
  unlocked: boolean;
}

/** 按内容字数估算所需停留秒数（30s~300s）。 */
export function requiredSecondsForChars(totalChars: number): number {
  const seconds = Math.round((totalChars / CHARS_PER_MINUTE) * 60);
  return Math.min(MAX_SECONDS, Math.max(MIN_SECONDS, seconds));
}

export function useReadingGate(
  /** 内容标识：换 Day / 换讲义时传入不同值以重置门禁 */
  contentKey: string | number,
  /** 内容总字数（0 表示内容未就绪，门禁不推进） */
  totalChars: number,
  /** 为 true 时门禁停用（如已通过的天、内容为空），unlocked 恒为 true */
  disabled: boolean,
): ReadingGateState & {
  /** 绑到讲义内容容器上，用于测算滚动进度 */
  contentRef: React.RefObject<HTMLDivElement | null>;
} {
  const requiredSeconds = requiredSecondsForChars(totalChars);
  const [dwellSeconds, setDwellSeconds] = useState(0);
  const [scrollProgress, setScrollProgress] = useState(0);
  const [reachedBottom, setReachedBottom] = useState(false);
  const contentRef = useRef<HTMLDivElement | null>(null);

  // 换内容 / 字数变化（异步加载完成）时重置进度
  useEffect(() => {
    setDwellSeconds(0);
    setScrollProgress(0);
    setReachedBottom(false);
  }, [contentKey, totalChars]);

  // 停留计时：每秒 +1，页面隐藏时暂停
  useEffect(() => {
    if (disabled || totalChars <= 0 || dwellSeconds >= requiredSeconds) return;
    const timer = setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      setDwellSeconds((s) => Math.min(requiredSeconds, s + 1));
    }, 1000);
    return () => clearInterval(timer);
  }, [disabled, totalChars, dwellSeconds, requiredSeconds]);

  // 滚动进度：捕获阶段监听 document 的 scroll（scroll 不冒泡），+ resize + 初次测算
  useEffect(() => {
    if (disabled || totalChars <= 0) return;

    const update = () => {
      const el = contentRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      const vh = window.innerHeight || 1;
      // 进度 = 内容顶部已越过「视口底部」的比例；内容底部到达视口底部附近时到 1
      const raw = (vh - rect.top) / Math.max(rect.height, 1);
      const progress = Math.min(1, Math.max(0, raw));
      setScrollProgress((prev) =>
        Math.abs(prev - progress) < 0.01 ? prev : progress,
      );
      if (rect.bottom - BOTTOM_MARGIN_PX <= vh || progress >= 1) {
        setReachedBottom(true);
      }
    };

    update();
    // 内容可能异步渲染（折叠展开、图片加载），稍后再补一次测算
    const timer = setTimeout(update, 300);
    document.addEventListener("scroll", update, true);
    window.addEventListener("resize", update);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("scroll", update, true);
      window.removeEventListener("resize", update);
    };
  }, [disabled, totalChars, contentKey]);

  const dwellDone = dwellSeconds >= requiredSeconds;
  const unlocked = disabled || (totalChars > 0 && dwellDone && reachedBottom);

  return {
    requiredSeconds,
    dwellSeconds,
    dwellDone,
    scrollProgress,
    reachedBottom,
    unlocked,
    contentRef,
  };
}
