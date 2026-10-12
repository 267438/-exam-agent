/**
 * 轻量 Markdown 解析（纯函数，无 React 依赖，因此可被 Node 脚本直接测试）。
 *
 * 只覆盖学习笔记实际用到的语法子集，输出结构化块，由 MarkdownView 渲染。
 * 不支持的语法按普通段落原样输出，**不丢内容**。
 */

/** 解析后的内容块 */
export type MarkdownBlock =
  | { kind: "heading"; level: number; text: string }
  | { kind: "code"; lang: string; lines: string[] }
  | { kind: "table"; header: string[]; rows: string[][] }
  | { kind: "quote"; lines: string[] }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "hr" }
  | { kind: "p"; text: string };

/** 行内语法：粗体 / 行内代码 / 链接 */
export const INLINE_PATTERN = "(\\*\\*[^*]+\\*\\*|`[^`]+`|\\[[^\\]]+\\]\\([^)\\s]+\\))";

/** 表格分隔行，如 |---|---| 或 |:--:|--| */
const TABLE_DIVIDER = /^\|[\s:|-]+\|$/;

/** 判断一行是否开启一个新的块（用于段落收集时断句） */
export function startsBlock(line: string, next = ""): boolean {
  if (!line) return false;
  if (/^#{1,6}\s/.test(line)) return true;
  if (/^```/.test(line)) return true;
  if (line.startsWith(">")) return true;
  if (/^[-*+]\s+/.test(line)) return true;
  if (/^\d+[.)]\s+/.test(line)) return true;
  if (/^(-{3,}|\*{3,})$/.test(line)) return true;
  if (line.startsWith("|")) return true; // 表格行 / 表头（下一行是分隔行）
  if (next && TABLE_DIVIDER.test(next)) return true;
  return false;
}

/** 切分表格行：去掉首尾竖线后按 | 拆分 */
export function splitRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((cell) => cell.trim());
}

/** 小节标题展示：笔记里仍写「常见面试题」，页面上显示「常见问题」。 */
export function displayHeading(text: string): string {
  return text.split("常见面试题").join("常见问题");
}

/** 把 Markdown 源码切成块 */
export function parseMarkdown(src: string): MarkdownBlock[] {
  const lines = (src ?? "").replace(/\r\n/g, "\n").split("\n");
  const blocks: MarkdownBlock[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i].trim();

    if (!line) {
      i += 1;
      continue;
    }

    // 围栏代码块（```lang ... ```）
    const fence = /^```(\w*)\s*$/.exec(line);
    if (fence) {
      const body: string[] = [];
      i += 1;
      while (i < lines.length && !/^```\s*$/.test(lines[i].trim())) {
        body.push(lines[i]);
        i += 1;
      }
      i += 1; // 跳过收尾围栏
      blocks.push({ kind: "code", lang: fence[1] || "text", lines: body });
      continue;
    }

    // 分隔线
    if (/^(-{3,}|\*{3,})$/.test(line)) {
      blocks.push({ kind: "hr" });
      i += 1;
      continue;
    }

    // 标题
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    if (heading) {
      blocks.push({ kind: "heading", level: heading[1].length, text: heading[2].trim() });
      i += 1;
      continue;
    }

    // 表格：当前行是表头，且下一行是分隔行
    if (line.startsWith("|") && TABLE_DIVIDER.test((lines[i + 1] ?? "").trim())) {
      const header = splitRow(lines[i]);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        rows.push(splitRow(lines[i]));
        i += 1;
      }
      blocks.push({ kind: "table", header, rows });
      continue;
    }

    // 引用（连续的 > 行合并为一个块）
    if (line.startsWith(">")) {
      const body: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) {
        body.push(lines[i].trim().replace(/^>\s?/, ""));
        i += 1;
      }
      blocks.push({ kind: "quote", lines: body });
      continue;
    }

    // 列表（含缩进续行）
    const ulMatched = /^[-*+]\s+/.test(line);
    const olMatched = /^\d+[.)]\s+/.test(line);
    if (ulMatched || olMatched) {
      const marker = ulMatched ? /^[-*+]\s+/ : /^\d+[.)]\s+/;
      const items: string[] = [];
      while (i < lines.length) {
        const cur = lines[i].trim();
        if (!cur) break;
        if (marker.test(cur)) {
          items.push(cur.replace(marker, ""));
          i += 1;
          continue;
        }
        // 缩进续行 → 并入上一条；但缩进的「围栏/标题」是嵌套的独立块，需交出控制权
        if (/^\s{2,}\S/.test(lines[i]) && items.length > 0 && !/^(```|#{1,6}\s)/.test(cur)) {
          items[items.length - 1] += ` ${cur}`;
          i += 1;
          continue;
        }
        break;
      }
      blocks.push({ kind: "list", ordered: olMatched, items });
      continue;
    }

    // 段落：收集到空行或下一个块的开始
    const buf: string[] = [];
    while (i < lines.length) {
      const cur = lines[i].trim();
      if (!cur) break;
      if (buf.length > 0 && startsBlock(cur, (lines[i + 1] ?? "").trim())) break;
      buf.push(cur);
      i += 1;
    }
    blocks.push({ kind: "p", text: buf.join("\n") });
  }

  return blocks;
}
