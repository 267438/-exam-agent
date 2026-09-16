"use client";

/**
 * 阅读门禁的共享 UI（CHG-030），大模型学习与自定义课程两个看板共用：
 *
 * - `ReadingGateBadge`：讲义面板底部的阅读进度条（停留时长 + 滚动进度）；
 * - `QuizGateLocked`：小测面板的锁定占位——门禁未满足时替换题目区渲染。
 *
 * 门禁语义：先读讲义再做题。已通过的天不受门禁约束（由调用方用
 * `useReadingGate` 的 disabled 参数处理），这里只负责展示。
 *
 * 视觉（CHG-032）：改用设计 token。主色只给倒计时数字与进度条，
 * 容器保持中性灰；解锁后用 success 语义色（状态反馈允许用绿）。
 */

import type { ReadingGateState } from "@/hooks/useReadingGate";

/** 剩余秒数 → mm:ss（等宽数字，跳秒时不抖动） */
function formatCountdown(totalSeconds: number): string {
  const s = Math.max(0, Math.round(totalSeconds));
  const mm = Math.floor(s / 60).toString().padStart(2, "0");
  const ss = (s % 60).toString().padStart(2, "0");
  return `${mm}:${ss}`;
}

/**
 * 讲义面板内的阅读进度提示（门禁启用时才渲染）。
 *
 * 视觉定位是「环境信息」而非横幅：单行 slim 条（~32px）+ 中性灰容器，
 * 主色只给倒计时数字与进度条；不抢讲义的注意力。解锁后折叠为绿色一行。
 */
export function ReadingGateBadge({ gate }: { gate: ReadingGateState }) {
  if (gate.unlocked) {
    return (
      <p className="mt-3 flex items-center gap-1.5 text-xs text-success-strong">
        <span className="inline-flex h-4 w-4 items-center justify-center rounded-full bg-success-subtle text-[10px]">
          ✓
        </span>
        阅读已解锁，可作答下方「📝 小测」。
      </p>
    );
  }
  const dwellPct = Math.min(100, Math.round((gate.dwellSeconds / gate.requiredSeconds) * 100));
  const scrollPct = Math.round(gate.scrollProgress * 100);
  // 两个条件都满足才解锁，整体进度取两者较小值（短板即真实进度）
  const overall = Math.min(dwellPct, scrollPct);
  const remaining = formatCountdown(gate.requiredSeconds - gate.dwellSeconds);
  return (
    <div className="mt-3 flex h-8 items-center gap-3 rounded-md border border-line bg-subtle px-3 text-xs text-secondary">
      <span className="shrink-0">🔒 读满时长并滑到底部后解锁小测</span>
      <span
        className="shrink-0 font-mono text-sm tabular-nums text-primary"
        title="剩余阅读时长"
      >
        {remaining}
      </span>
      <div
        className="h-1 flex-1 overflow-hidden rounded-full bg-hover"
        title={`阅读时长 ${dwellPct}% · 已读 ${scrollPct}%`}
      >
        <div
          className="h-full bg-primary transition-all duration-500"
          style={{ width: `${overall}%` }}
        />
      </div>
      <span className="shrink-0 tabular-nums">
        已读 {scrollPct}%
        {gate.reachedBottom && <span className="text-success"> ✓</span>}
      </span>
    </div>
  );
}

/** 小测面板的锁定占位（门禁未满足时替换题目渲染） */
export function QuizGateLocked({
  day,
  gate,
}: {
  day: number;
  /** 该 Day 的门禁状态；undefined 表示讲义尚未加载（还没开始读） */
  gate: ReadingGateState | undefined;
}) {
  return (
    <div className="space-y-2 rounded-lg border border-line bg-subtle px-4 py-6 text-center">
      <p className="text-2xl">🔒</p>
      <p className="text-sm font-medium text-ink">小测题目暂未解锁</p>
      <p className="text-xs leading-relaxed text-secondary">
        请先在上方「📖 学习内容 / 讲义」阅读 Day {day}：
        <br />
        停留满预计阅读时长，并滑动到讲义底部后，题目会自动显示。
      </p>
      {gate ? (
        <p className="text-xs text-muted">
          当前进度：阅读 {Math.min(gate.dwellSeconds, gate.requiredSeconds)}/
          {gate.requiredSeconds} 秒 · 已读 {Math.round(gate.scrollProgress * 100)}%
          {gate.reachedBottom ? "（已到底部）" : ""}
        </p>
      ) : (
        <p className="text-xs text-muted">讲义加载后开始计时。</p>
      )}
    </div>
  );
}
