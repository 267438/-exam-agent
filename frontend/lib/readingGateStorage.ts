/**
 * 阅读门禁的本地持久化：把「该课该天已解锁」记到 localStorage，
 * 让刷新 / 重开浏览器不必重新读满时长（CHG-047）。
 *
 * 只存布尔标记 `"1"`，**不含任何鉴权信息**（令牌只存 httpOnly Cookie，见 AGENTS.md 第 13 条）。
 *
 * 可用性兜底：SSR（无 localStorage）、隐私模式 / 被禁用 / 配额满（读写抛异常）
 * 一律吞掉并降级为「本次会话内不持久化」——门禁行为退回改动前，
 * 且「我已读完」按钮在会话内仍然生效（解锁同时会补内存里的 gateMap）。
 *
 * 变更通知：本文件额外提供 `subscribeGateChange`，配合 `useSyncExternalStore`
 * 让所有读取方（含其他标签页）在标记变化后立即重读。
 */

/** 本页写盘后派发的自定义事件名：同页写盘不会触发 `storage` 事件，故自带一个 */
const GATE_CHANGE_EVENT = "reading-gate:change";

/**
 * 取 localStorage 句柄。
 *
 * @returns 浏览器里的 localStorage；SSR 或访问即抛异常时返回 null
 */
function getStorage(): Storage | null {
  try {
    // 用 typeof 判断而非类型断言：SSR 下 localStorage 未定义
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    // 部分浏览器在禁用本地存储时，读取 localStorage 本身就抛异常
    return null;
  }
}

/**
 * 该 key 是否已标记解锁。
 *
 * @param storageKey 由 `lib/readingGate` 的构造函数给出
 * @returns 已标记为 true；读不到（SSR / 异常 / 从未写过）一律 false
 */
export function isGateUnlocked(storageKey: string): boolean {
  try {
    return getStorage()?.getItem(storageKey) === "1";
  } catch {
    return false;
  }
}

/**
 * 把该 key 标记为已解锁（幂等），并通知本页订阅者立即重读。
 *
 * @param storageKey 由 `lib/readingGate` 的构造函数给出
 * @returns 无返回值；写失败（配额满 / 被禁用）静默忽略
 */
export function markGateUnlocked(storageKey: string): void {
  try {
    getStorage()?.setItem(storageKey, "1");
    // 同页写盘不会触发 storage 事件，因此自带一个事件通知订阅者
    if (typeof window !== "undefined") {
      window.dispatchEvent(new Event(GATE_CHANGE_EVENT));
    }
  } catch {
    // 配额满或存储被禁用：忽略，降级为会话内不持久化
  }
}

/**
 * 订阅门禁标记的变化，供 `useSyncExternalStore` 使用。
 *
 * 覆盖两个来源：本页写盘（自定义事件）与其他标签页写盘（`storage` 事件）。
 *
 * @param onChange 标记可能变化时的回调
 * @returns 取消订阅函数；SSR 下为空实现
 */
export function subscribeGateChange(onChange: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  window.addEventListener(GATE_CHANGE_EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(GATE_CHANGE_EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}
