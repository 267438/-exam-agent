/**
 * 大屏题库与课程原文的一致性校验（docs/specs/2026-09-23-showcase-design.md §6.4）。
 *
 * 只读 docs/ 下的课程原文，不回写。
 *
 * 校验内容：
 * 1. 每条 sourceHeading 能在对应课、对应天的原文里找到（### 知识点 N：<标题>）。
 * 2. prompt ≤ 24 字、reveal ≤ 90 字、alsoToday ≤ 2 个（按字符计，代码词也算）。
 * 3. agent-learning 的 day ≤ 4（Day 5 起是用户私有生成内容，不得上公共屏）。
 * 4. 两门课在题库里都至少 1 条（轮播要交替）。
 *
 * 运行：node scripts/test-showcase-items.mjs
 * 退出码：0 通过，1 失败。
 */

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { SHOWCASE_ITEMS } from "../lib/showcase/items.ts";
import { SHOWCASE_PATHS } from "../lib/showcase/paths.ts";

const HERE = dirname(fileURLToPath(import.meta.url));
// frontend/ 的上一级是仓库根，docs/ 在根下
const DOCS = join(HERE, "..", "..", "docs");

const PROMPT_MAX = 24;
const REVEAL_MAX = 90;
const ALSO_MAX = 2;
const AGENT_MAX_DAY = 4;

let failures = 0;
function fail(msg) {
  failures += 1;
  console.error(`  ✗ ${msg}`);
}

function pad(n) {
  return String(n).padStart(2, "0");
}

/** 读取某天原文全文。 */
function readDay(slug, day) {
  const rel =
    slug === "agent-learning"
      ? join("ai-learning", `ai-learning-day${pad(day)}.md`)
      : join("public-courses", slug, `day-${pad(day)}.md`);
  return readFileSync(join(DOCS, rel), "utf8");
}

/** 原文里某天的三级知识点标题集合（去掉「知识点 N：」前缀）。 */
function knowledgeHeadings(markdown) {
  const set = new Set();
  const re = /^###\s+知识点\s*\d+\s*[：:]\s*(.+)$/gm;
  let m;
  while ((m = re.exec(markdown)) !== null) {
    set.add(m[1].trim());
  }
  return set;
}

const dayCache = new Map();
function headingsFor(slug, day) {
  const key = `${slug}:${day}`;
  if (!dayCache.has(key)) {
    try {
      dayCache.set(key, knowledgeHeadings(readDay(slug, day)));
    } catch {
      return null;
    }
  }
  return dayCache.get(key);
}

console.log(`校验 ${SHOWCASE_ITEMS.length} 条大屏题库条目\n`);

const seenCourses = new Set();

for (const item of SHOWCASE_ITEMS) {
  const tag = `${item.courseSlug} Day ${item.day}（${item.sourceHeading}）`;
  seenCourses.add(item.courseSlug);

  // 1. 原文标题对照
  const headings = headingsFor(item.courseSlug, item.day);
  if (headings === null) {
    fail(`${tag}：找不到该课第 ${item.day} 天的原文文件`);
  } else if (!headings.has(item.sourceHeading)) {
    fail(
      `${tag}：原文里没有这个知识点标题。现有：${[...headings].join(" / ") || "（无）"}`,
    );
  }

  // 2. 字数上限
  if ([...item.prompt].length > PROMPT_MAX) {
    fail(`${tag}：prompt ${[...item.prompt].length} 字 > ${PROMPT_MAX}：${item.prompt}`);
  }
  if ([...item.reveal].length > REVEAL_MAX) {
    fail(`${tag}：reveal ${[...item.reveal].length} 字 > ${REVEAL_MAX}`);
  }
  if (item.alsoToday.length > ALSO_MAX) {
    fail(`${tag}：alsoToday ${item.alsoToday.length} 个 > ${ALSO_MAX}`);
  }

  // 3. agent-learning 只允许 Day 1-4
  if (item.courseSlug === "agent-learning" && item.day > AGENT_MAX_DAY) {
    fail(`${tag}：agent-learning 仅允许 Day 1-${AGENT_MAX_DAY}`);
  }

  // 4. 路线表里要有这一天
  const path = SHOWCASE_PATHS[item.courseSlug];
  if (!path) {
    fail(`${tag}：paths.ts 里没有这门课`);
  } else if (path.days && !path.days.some((d) => d.day === item.day)) {
    fail(`${tag}：paths.ts 的 java 路线里没有 Day ${item.day}`);
  } else if (
    path.stages &&
    !path.stages.some((s) => item.day >= s.fromDay && item.day <= s.toDay)
  ) {
    fail(`${tag}：paths.ts 的阶段表覆盖不到 Day ${item.day}`);
  }
}

for (const slug of Object.keys(SHOWCASE_PATHS)) {
  if (!seenCourses.has(slug)) {
    fail(`题库里没有 ${slug} 的条目，轮播无法交替`);
  }
}

if (failures > 0) {
  console.error(`\n${failures} 项不通过`);
  process.exit(1);
}
console.log("全部通过");
