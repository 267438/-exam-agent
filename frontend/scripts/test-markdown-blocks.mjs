/**
 * Markdown 块解析冒烟测试（纯 Node，无测试框架、无额外依赖）。
 *
 * 运行：npm run test:markdown   或   node scripts/test-markdown-blocks.mjs
 *
 * 两部分：
 *   1. 语法用例 —— 逐条覆盖解析器支持的语法；
 *   2. 真实笔记校验 —— 直接解析 docs/ai-learning/*.md，
 *      断言「源码里的每一个标题都在结果里被识别为标题」（即没有块被漏解析）。
 */

import { readFileSync, readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { displayHeading, parseMarkdown } from "../components/ai-learning/markdownBlocks.ts";
import { knowledgePointMark } from "../lib/knowledgePointMark.ts";

const HERE = dirname(fileURLToPath(import.meta.url));
const DOCS_DIR = join(HERE, "..", "..", "docs", "ai-learning");

let failed = 0;

function check(label, actual, expected) {
  const ok = JSON.stringify(actual) === JSON.stringify(expected);
  console.log(`${ok ? "PASS" : "FAIL"} | ${label}${ok ? "" : `\n       实际 = ${JSON.stringify(actual)}\n       期望 = ${JSON.stringify(expected)}`}`);
  if (!ok) failed += 1;
}

function assert(label, condition, detail = "") {
  console.log(`${condition ? "PASS" : "FAIL"} | ${label}${condition ? "" : `  ${detail}`}`);
  if (!condition) failed += 1;
}

// ---------------- 1. 语法用例 ----------------

console.log("--- 标题 ---");
check("常见面试题标题展示为常见问题", displayHeading("常见面试题"), "常见问题");
check(
  "知识点标题拆成序号和名称",
  knowledgePointMark("知识点 2：向量检索", 2),
  { label: "知识点 2", name: "向量检索" },
);
check(
  "只有名称时按题号补知识点",
  knowledgePointMark("包装类缓存", 1),
  { label: "知识点 1", name: "包装类缓存" },
);

check("逐级标题", parseMarkdown("# 一级\n\n## 二级\n\n#### 四级"), [
  { kind: "heading", level: 1, text: "一级" },
  { kind: "heading", level: 2, text: "二级" },
  { kind: "heading", level: 4, text: "四级" },
]);

console.log("--- 代码块 ---");
const codeSrc = "说明文字\n\n```java\npublic class A {\n    // 不是标题 # 注释\n}\n```\n\n结尾";
check("围栏代码块（含 # 干扰）", parseMarkdown(codeSrc), [
  { kind: "p", text: "说明文字" },
  { kind: "code", lang: "java", lines: ["public class A {", "    // 不是标题 # 注释", "}"] },
  { kind: "p", text: "结尾" },
]);

console.log("--- 表格 ---");
check("表格 + 交替行", parseMarkdown("| 概念 | Java 世界 |\n|------|-----------|\n| 标识 | `hashCode()` |\n| 匹配 | equals() |"), [
  {
    kind: "table",
    header: ["概念", "Java 世界"],
    rows: [["标识", "`hashCode()`"], ["匹配", "equals()"]],
  },
]);

console.log("--- 列表 ---");
check("无序列表", parseMarkdown("- 第一条\n- 第二条"), [
  { kind: "list", ordered: false, items: ["第一条", "第二条"] },
]);
check("有序列表", parseMarkdown("1. 第一步\n2. 第二步"), [
  { kind: "list", ordered: true, items: ["第一步", "第二步"] },
]);
check("列表缩进续行并入上一条", parseMarkdown("- 第一条\n    续行内容\n- 第二条"), [
  { kind: "list", ordered: false, items: ["第一条 续行内容", "第二条"] },
]);

console.log("--- 引用 / 分隔线 / 段落 ---");
check("引用多行合并", parseMarkdown("> 第一行\n> 第二行"), [
  { kind: "quote", lines: ["第一行", "第二行"] },
]);
check("分隔线", parseMarkdown("上文\n\n---\n\n下文"), [
  { kind: "p", text: "上文" },
  { kind: "hr" },
  { kind: "p", text: "下文" },
]);
check("段落保留源换行", parseMarkdown("第一句\n第二句\n\n新段落"), [
  { kind: "p", text: "第一句\n第二句" },
  { kind: "p", text: "新段落" },
]);
check("段落遇到新块即断开", parseMarkdown("正文\n- 列表项"), [
  { kind: "p", text: "正文" },
  { kind: "list", ordered: false, items: ["列表项"] },
]);

console.log("--- 容错 ---");
check("空输入", parseMarkdown(""), []);
check("undefined 输入不抛错", parseMarkdown(undefined), []);
check("无标题的裸文本原样保留", parseMarkdown("纯文本一行"), [{ kind: "p", text: "纯文本一行" }]);

// ---------------- 2. 真实笔记校验 ----------------

console.log("--- 真实笔记（docs/ai-learning/*.md）---");
const files = readdirSync(DOCS_DIR).filter((f) => f.endsWith(".md"));
assert("找到笔记文件", files.length > 0, `目录 ${DOCS_DIR}`);

for (const file of files) {
  const src = readFileSync(join(DOCS_DIR, file), "utf8");
  const blocks = parseMarkdown(src);

  // 源码中的标题（排除代码块内的 # 行）应与解析出的标题逐一对应
  const inCode = [];
  let inFence = false;
  for (const raw of src.replace(/\r\n/g, "\n").split("\n")) {
    const t = raw.trim();
    if (/^```/.test(t)) {
      inFence = !inFence;
      inCode.push(true);
      continue;
    }
    inCode.push(inFence);
  }
  const srcHeadings = src
    .replace(/\r\n/g, "\n")
    .split("\n")
    .map((line, idx) => ({ line: line.trim(), skip: inCode[idx] }))
    .filter((x) => !x.skip)
    .map((x) => /^(#{1,6})\s+(.+)$/.exec(x.line))
    .filter(Boolean)
    .map((m) => m[2].trim());

  const outHeadings = blocks.filter((b) => b.kind === "heading").map((b) => b.text);

  check(`${file} 标题数量一致 (${srcHeadings.length})`, outHeadings.length, srcHeadings.length);
  assert(
    `${file} 标题文本与顺序一致`,
    JSON.stringify(outHeadings) === JSON.stringify(srcHeadings),
    `首个不一致处：${outHeadings.findIndex((h, i) => h !== srcHeadings[i])}`,
  );

  // 没有任何块把 Markdown 标记漏成正文
  const leaked = blocks.filter((b) => {
    const text = b.kind === "p" ? b.text : b.kind === "heading" ? b.text : "";
    return /^#{1,6}\s/.test(text) || text.includes("```");
  });
  assert(`${file} 无未解析的 Markdown 标记`, leaked.length === 0, JSON.stringify(leaked));

  // 表格块数量应等于源码里的分隔行数量
  const srcTables = src.replace(/\r\n/g, "\n").split("\n").filter((l) => /^\|[\s:|-]+\|$/.test(l.trim())).length;
  const outTables = blocks.filter((b) => b.kind === "table").length;
  check(`${file} 表格数量一致`, outTables, srcTables);

  // 代码块数量应等于围栏对数
  const outCode = blocks.filter((b) => b.kind === "code").length;
  check(`${file} 代码块数量一致`, outCode, Math.floor(src.replace(/\r\n/g, "\n").split("\n").filter((l) => /^```/.test(l.trim())).length / 2));
}

console.log();
if (failed > 0) {
  console.log(`❌ ${failed} 项失败`);
  process.exit(1);
}
console.log("✅ 全部通过");
