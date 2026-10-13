/** 未提交的选择和文字按用户与对局隔离；登出时清掉。 */
const PREFIX = "theater-draft:";

export type TheaterDraft = { choiceId: string; reason: string };

export function theaterDraftKey(userId: string, runId: string, sceneId: string) {
  return `${PREFIX}${userId}:${runId}:${sceneId}`;
}

export function readTheaterDraft(key: string): TheaterDraft | null {
  try {
    const saved = JSON.parse(localStorage.getItem(key) || "null") as { at?: number; data?: TheaterDraft } | null;
    if (saved?.data && Date.now() - (saved.at || 0) < 86_400_000) return saved.data;
    localStorage.removeItem(key);
  } catch {
    /* 存储不可用时仍可继续作答 */
  }
  return null;
}

export function saveTheaterDraft(key: string, data: TheaterDraft) {
  try {
    localStorage.setItem(key, JSON.stringify({ at: Date.now(), data }));
  } catch {
    /* 作答不依赖本地存储 */
  }
}

export function removeTheaterDraft(key: string) {
  try {
    localStorage.removeItem(key);
  } catch {
    /* 无可清理草稿 */
  }
}

export function clearTheaterDrafts() {
  try {
    for (const key of Object.keys(localStorage)) {
      if (key.startsWith(PREFIX)) localStorage.removeItem(key);
    }
  } catch {
    /* 未提供浏览器存储 */
  }
}

export function newRequestId() {
  return crypto.randomUUID().replace(/-/g, "");
}
