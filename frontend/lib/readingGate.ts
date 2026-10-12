/**
 * 阅读门禁的纯逻辑（无 React、无 DOM 依赖）。
 *
 * 拆到 `lib/` 的原因：仓库既有约定是「纯函数放 lib/ 以便被 Node 脚本直接 import 测试」
 * （见 ADR D16 与 `lib/materialValidation.ts`）。若留在 `hooks/useReadingGate.ts`，
 * 测试就得 import 一个依赖 react 的模块。
 *
 * 本文件只提供「估时」与「持久化 key」两类事实，不含门禁 UI 判定。
 */

/** 阅读速度假设：每分钟可读字数（CHG-047 由 300 下调，贴近考公材料的精读速度） */
export const CHARS_PER_MINUTE = 200;

/** 所需停留时长的下限（秒）：内容极短时也给足缓冲 */
export const MIN_SECONDS = 30;

/** 所需停留时长的上限（秒）：CHG-047 由 300 上调到 600 */
export const MAX_SECONDS = 600;

/** 持久化 key 的统一前缀（含版本号 v1，便于日后整体失效旧数据） */
export const READING_GATE_PREFIX = "exam-agent:reading-gate:v1";

/**
 * 按内容字数估算所需停留秒数。
 *
 * @param totalChars 可读字数（由 `countReadableChars` 得到）
 * @returns 钳制在 `[MIN_SECONDS, MAX_SECONDS]` 区间的整数秒数
 */
export function requiredSecondsForChars(totalChars: number): number {
  const seconds = Math.round((totalChars / CHARS_PER_MINUTE) * 60);
  return Math.min(MAX_SECONDS, Math.max(MIN_SECONDS, seconds));
}

/**
 * 统计 Markdown 的「可读字数」：剥离渲染时不可见的记号，只数非空白字符。
 *
 * 仅用于门禁估时，**不得**用于展示（展示字数另有后端字段 `total_chars`，
 * 那是原始 Markdown 长度，两者刻意不同）。
 *
 * 与 `components/ai-learning/markdownBlocks.ts` 一致地做围栏感知：
 * 只剥围栏**标记行**、保留代码正文（代码是用户要读的内容，剥掉会低估
 * 代码密集型讲义的时长），且围栏内的 `#` / `-` 不当作 Markdown 记号。
 *
 * @param markdown 原始 Markdown 文本；空值按 0 处理
 * @returns 剥离记号后的非空白字符数
 */
export function countReadableChars(markdown: string): number {
  if (!markdown) return 0;

  // 先归一换行并去掉 HTML 注释（注释可跨行，故须在切行前处理）
  const lines = markdown
    .replace(/\r\n/g, "\n")
    .replace(/<!--[\s\S]*?-->/g, "")
    .split("\n");

  let count = 0;
  /** 是否处于代码围栏内 */
  let inFence = false;

  for (const raw of lines) {
    const line = raw.trim();

    // 围栏标记行本身不计字，只翻转围栏状态
    if (line.startsWith("```")) {
      inFence = !inFence;
      continue;
    }

    if (!inFence) {
      // 空行、分隔线、表格分隔行都不含可读内容
      if (!line) continue;
      if (/^(-{3,}|\*{3,}|_{3,})$/.test(line)) continue;
      if (/^\|[\s:|-]+\|$/.test(line)) continue;
    }

    let text = line;
    if (!inFence) {
      text = text
        .replace(/^#{1,6}\s+/, "") // 标题号
        .replace(/^>+\s?/, "") // 引用符
        .replace(/^([-*+]|\d+[.)])\s+/, "") // 列表符
        .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1") // 链接/图片：留文字、丢 URL
        .replace(/`{1,3}/g, "") // 行内代码的反引号
        .replace(/\*\*|__|~~|\*/g, "") // 强调符
        .replace(/\|/g, ""); // 表格列分隔符
    }

    count += (text.match(/\S/g) ?? []).length;
  }

  return count;
}

/**
 * 构造门禁持久化 key。
 *
 * @param scope 课件作用域（见下面两个语义化构造器）
 * @param day 天次
 * @returns `` `${READING_GATE_PREFIX}:${scope}:${day}` ``
 */
export function readingGateStorageKey(scope: string, day: number | string): string {
  return `${READING_GATE_PREFIX}:${scope}:${day}`;
}

/**
 * 平台课（公开课）的门禁持久化 key。
 *
 * @param courseSlug 课程 slug
 * @param day 天次
 * @returns 带 `slug:` 命名空间的 key——避免「名为 1 的 slug」与「id=1 的自定义课」撞 key
 */
export function platformReadingGateKey(courseSlug: string, day: number): string {
  return readingGateStorageKey(`slug:${courseSlug}`, day);
}

/**
 * 自定义课程的门禁持久化 key。
 *
 * @param courseId 自定义课程主键
 * @param day 天次
 * @returns 带 `custom:` 命名空间的 key
 */
export function customReadingGateKey(courseId: number, day: number): string {
  return readingGateStorageKey(`custom:${courseId}`, day);
}
