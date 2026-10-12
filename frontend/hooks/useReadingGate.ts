"use client";

/**
 * 阅读门禁 Hook（CHG-030；CHG-047 扩展持久化与跳过）：
 * 「在讲义上停留足够时长 + 滑动到底部」双条件，两者都满足后才解锁小测。
 *
 * 估时与 key 构造在 `lib/readingGate`（纯函数，可被 Node 脚本直接测试），
 * 持久化读写在 `lib/readingGateStorage`。
 *
 * - 所需时长按内容字数估算，钳制在 30s~600s（CHG-047 由 300 字/分钟与 300s 上限调整）；
 * - 停留计时在页面隐藏（切标签页）时暂停，防止挂机等时长；
 * - 滚动进度用「内容底部到达视口底部」判定；scroll 事件不冒泡，
 *   因此在 document 上以**捕获阶段**监听，兼容任意嵌套滚动容器
 *   （公开课看板的页面级滚动轴是 `main`，自定义课程看板同理）；
 * - CHG-047：双条件满足后把「已解锁」写入 localStorage（`options.storageKey`），
 *   刷新 / 重开浏览器不再重等；标记变化时（本页写盘或跨标签页写盘）由
 *   `subscribeGateChange` + `useSyncExternalStore` 立即重读。
 *
 * 门禁是纯前端体验约束（防「不读讲义直接蒙题」），**不是安全边界**；
 * 真正的学习门控仍是服务端的小测成绩，两者互不替代。
 *
 * 返回 `{ state, contentRef }` 两个边界：渲染只消费 `state`，
 * 不要把 ref 混进上报给小测面板的状态对象。
 */

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { requiredSecondsForChars } from "@/lib/readingGate";
import { isGateUnlocked, markGateUnlocked, subscribeGateChange } from "@/lib/readingGateStorage";

/** 「到达底部」的判定余量（px）：内容底部进入视口底部上方该距离即算到底 */
const BOTTOM_MARGIN_PX = 80;

/** SSR 快照：服务端没有 localStorage，恒为「未解锁」 */
const getServerUnlocked = () => false;

export interface ReadingGateState {
  /** 所需停留秒数（按内容长度估算） */
  requiredSeconds: number;
  /** 已停留秒数（页面隐藏时暂停计时） */
  dwellSeconds: number;
  /** 停留时长条件是否已满足（已持久化解锁时恒为 true） */
  dwellDone: boolean;
  /** 阅读滚动进度 0~1 */
  scrollProgress: number;
  /** 是否已滑动到内容底部（已持久化解锁时恒为 true） */
  reachedBottom: boolean;
  /** 双条件均满足（含持久化解锁，或未启用门禁） */
  unlocked: boolean;
}

type GateSnapshot = {
  key: string | number;
  chars: number;
  dwellSeconds: number;
  scrollProgress: number;
  reachedBottom: boolean;
};

export function useReadingGate(
  /** 内容标识：换 Day / 换讲义时传入不同值以重置门禁 */
  contentKey: string | number,
  /** 内容总字数（0 表示内容未就绪，门禁不推进） */
  totalChars: number,
  /** 为 true 时门禁停用（如已通过的天、内容为空），unlocked 恒为 true */
  disabled: boolean,
  /** CHG-047 新增：持久化选项；不传则行为与改动前一致 */
  options?: {
    /** 该天门禁的持久化 key（由 `lib/readingGate` 的构造函数给出）；不传则不持久化 */
    storageKey?: string;
    /** 面板切换时暂停计时和滚动测算，保留本次阅读进度。 */
    active?: boolean;
  },
): {
  state: ReadingGateState;
  /** 绑到讲义内容容器上，用于测算滚动进度 */
  contentRef: React.RefObject<HTMLDivElement | null>;
} {
  const storageKey = options?.storageKey;
  const active = options?.active ?? true;
  const requiredSeconds = requiredSecondsForChars(totalChars);
  const contentRef = useRef<HTMLDivElement | null>(null);
  const [snapshot, setSnapshot] = useState<GateSnapshot>({
    key: contentKey,
    chars: totalChars,
    dwellSeconds: 0,
    scrollProgress: 0,
    reachedBottom: false,
  });

  if (snapshot.key !== contentKey || snapshot.chars !== totalChars) {
    setSnapshot({
      key: contentKey,
      chars: totalChars,
      dwellSeconds: 0,
      scrollProgress: 0,
      reachedBottom: false,
    });
  }

  const dwellSeconds =
    snapshot.key === contentKey && snapshot.chars === totalChars ? snapshot.dwellSeconds : 0;
  const scrollProgress =
    snapshot.key === contentKey && snapshot.chars === totalChars ? snapshot.scrollProgress : 0;
  const reachedBottom =
    snapshot.key === contentKey && snapshot.chars === totalChars ? snapshot.reachedBottom : false;

  // ==================== 持久化标记（CHG-047）====================
  // 用 useSyncExternalStore 订阅 localStorage 这个「外部源」：本页写盘（自定义
  // 事件）或跨标签页写盘（storage 事件）后立即重读。这样既不必传版本号，
  // 也不依赖「父组件恰好重渲染」这一隐晦耦合；SSR 由 getServerSnapshot 兜底。
  const getPersistedUnlocked = useCallback(
    () => (!disabled && storageKey ? isGateUnlocked(storageKey) : false),
    [disabled, storageKey],
  );
  const persistedUnlocked = useSyncExternalStore(
    subscribeGateChange,
    getPersistedUnlocked,
    getServerUnlocked,
  );

  // 停留计时：每秒 +1，页面隐藏时暂停；已持久化解锁时不再空转
  useEffect(() => {
    if (!active || disabled || totalChars <= 0 || persistedUnlocked || dwellSeconds >= requiredSeconds) {
      return;
    }
    const timer = setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      if (!contentRef.current?.getClientRects().length) return;
      setSnapshot((prev) => {
        if (prev.key !== contentKey || prev.chars !== totalChars) return prev;
        const next = Math.min(requiredSeconds, prev.dwellSeconds + 1);
        return next === prev.dwellSeconds ? prev : { ...prev, dwellSeconds: next };
      });
    }, 1000);
    return () => clearInterval(timer);
  }, [active, disabled, totalChars, dwellSeconds, requiredSeconds, contentKey, persistedUnlocked]);

  // 滚动进度：捕获阶段监听 document 的 scroll（scroll 不冒泡），+ resize + 初次测算
  useEffect(() => {
    if (!active || disabled || totalChars <= 0) return;

    const update = () => {
      const el = contentRef.current;
      if (!el || !el.getClientRects().length) return;
      const rect = el.getBoundingClientRect();
      const vh = window.innerHeight || 1;
      const raw = (vh - rect.top) / Math.max(rect.height, 1);
      const progress = Math.min(1, Math.max(0, raw));
      const atBottom = rect.bottom - BOTTOM_MARGIN_PX <= vh || progress >= 1;
      setSnapshot((prev) => {
        if (prev.key !== contentKey || prev.chars !== totalChars) return prev;
        const nextProgress =
          Math.abs(prev.scrollProgress - progress) < 0.01 ? prev.scrollProgress : progress;
        const nextBottom = prev.reachedBottom || atBottom;
        if (nextProgress === prev.scrollProgress && nextBottom === prev.reachedBottom) {
          return prev;
        }
        return { ...prev, scrollProgress: nextProgress, reachedBottom: nextBottom };
      });
    };

    update();
    const timer = setTimeout(update, 300);
    document.addEventListener("scroll", update, true);
    window.addEventListener("resize", update);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("scroll", update, true);
      window.removeEventListener("resize", update);
    };
  }, [active, disabled, totalChars, contentKey]);

  const dwellDone = dwellSeconds >= requiredSeconds;
  /** 本次会话内真正读满并滑到底（区别于持久化带来的「曾经读满」） */
  const earnedUnlock = totalChars > 0 && dwellDone && reachedBottom;
  const unlocked = disabled || persistedUnlocked || earnedUnlock;

  // 双条件自然满足即落盘（幂等）；「我已读完」按钮的写盘由看板侧完成
  useEffect(() => {
    if (disabled || !storageKey || !earnedUnlock) return;
    markGateUnlocked(storageKey);
  }, [disabled, storageKey, earnedUnlock]);

  return {
    state: {
      requiredSeconds,
      dwellSeconds,
      // 派生布尔 OR 上持久化标记，让状态对象自洽（不出现 unlocked:true 却条件为 false）
      dwellDone: persistedUnlocked || dwellDone,
      scrollProgress,
      reachedBottom: persistedUnlocked || reachedBottom,
      unlocked,
    },
    contentRef,
  };
}
