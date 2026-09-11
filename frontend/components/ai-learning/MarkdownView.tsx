"use client";

/**
 * 轻量 Markdown 渲染器（零第三方依赖）。
 *
 * 解析逻辑在 ./markdownBlocks.ts（纯函数、可独立测试），本文件只负责把块渲染成 React 元素。
 *
 * 安全约定：全部渲染为 React 元素，**不使用 dangerouslySetInnerHTML**，
 * 因此笔记正文里的任意 HTML 都会被当作纯文本转义，无 XSS 面。
 */

import { ReactNode, useMemo } from "react";

import { INLINE_PATTERN, parseMarkdown } from "@/components/ai-learning/markdownBlocks";

/** 行内渲染：把一段文本切成 React 节点，非语法部分原样输出（React 自动转义） */
function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const re = new RegExp(INLINE_PATTERN, "g");
  let last = 0;
  let seq = 0;
  let match: RegExpExecArray | null;

  while ((match = re.exec(text)) !== null) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    const token = match[0];
    const key = `${keyPrefix}-i${seq++}`;

    if (token.startsWith("**")) {
      nodes.push(
        <strong key={key} className="font-semibold text-gray-900">
          {token.slice(2, -2)}
        </strong>,
      );
    } else if (token.startsWith("`")) {
      nodes.push(
        <code
          key={key}
          className="px-1 py-0.5 rounded bg-gray-100 text-[0.85em] font-mono text-pink-600"
        >
          {token.slice(1, -1)}
        </code>,
      );
    } else {
      const link = /^\[([^\]]+)\]\(([^)\s]+)\)$/.exec(token);
      nodes.push(
        <a
          key={key}
          href={link?.[2] ?? "#"}
          target="_blank"
          rel="noreferrer"
          className="text-blue-600 hover:underline"
        >
          {link?.[1] ?? token}
        </a>,
      );
    }
    last = match.index + token.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

const HEADING_CLASS: Record<number, string> = {
  1: "text-xl font-bold text-gray-900 mt-5 mb-2",
  2: "text-lg font-bold text-gray-900 mt-5 mb-2",
  3: "text-base font-semibold text-gray-800 mt-4 mb-2",
  4: "text-sm font-semibold text-gray-800 mt-4 mb-2 pb-1 border-b border-gray-100",
  5: "text-sm font-semibold text-gray-700 mt-3 mb-1",
  6: "text-sm font-semibold text-gray-700 mt-3 mb-1",
};

export default function MarkdownView({
  content,
  className = "",
}: {
  content: string;
  className?: string;
}) {
  const blocks = useMemo(() => parseMarkdown(content), [content]);

  return (
    <div className={`text-sm leading-relaxed text-gray-700 ${className}`}>
      {blocks.map((block, index) => {
        const key = `b${index}`;
        switch (block.kind) {
          case "heading": {
            const Tag = `h${Math.min(Math.max(block.level, 1), 6)}` as
              | "h1"
              | "h2"
              | "h3"
              | "h4"
              | "h5"
              | "h6";
            return (
              <Tag key={key} className={HEADING_CLASS[block.level] ?? HEADING_CLASS[4]}>
                {renderInline(block.text, key)}
              </Tag>
            );
          }

          case "code":
            return (
              <div key={key} className="my-3 rounded-lg border border-gray-200 overflow-hidden">
                <div className="px-3 py-1 bg-gray-100 border-b border-gray-200">
                  <span className="text-[10px] font-mono uppercase tracking-wide text-gray-500">
                    {block.lang}
                  </span>
                </div>
                <pre className="overflow-x-auto px-3 py-2.5 bg-white text-xs leading-relaxed">
                  <code className="font-mono text-gray-800">{block.lines.join("\n")}</code>
                </pre>
              </div>
            );

          case "table":
            return (
              <div key={key} className="my-3 overflow-x-auto rounded-lg border border-gray-200">
                <table className="w-full border-collapse text-xs">
                  <thead>
                    <tr className="bg-gray-50">
                      {block.header.map((cell, ci) => (
                        <th
                          key={`${key}-h${ci}`}
                          className="border-b border-gray-200 px-2.5 py-1.5 text-left font-semibold text-gray-700 whitespace-nowrap"
                        >
                          {renderInline(cell, `${key}-h${ci}`)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {block.rows.map((row, ri) => (
                      <tr key={`${key}-r${ri}`} className={ri % 2 ? "bg-gray-50/60" : ""}>
                        {row.map((cell, ci) => (
                          <td
                            key={`${key}-r${ri}c${ci}`}
                            className="border-b border-gray-100 px-2.5 py-1.5 align-top text-gray-700"
                          >
                            {renderInline(cell, `${key}-r${ri}c${ci}`)}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );

          case "quote":
            return (
              <blockquote
                key={key}
                className="my-3 rounded-r-lg border-l-4 border-blue-200 bg-blue-50/60 px-3 py-2 text-gray-700"
              >
                {block.lines.map((ln, li) => (
                  <p key={`${key}-q${li}`} className="whitespace-pre-wrap">
                    {renderInline(ln, `${key}-q${li}`)}
                  </p>
                ))}
              </blockquote>
            );

          case "list":
            return block.ordered ? (
              <ol key={key} className="my-2 ml-5 list-decimal space-y-1">
                {block.items.map((item, li) => (
                  <li key={`${key}-l${li}`}>{renderInline(item, `${key}-l${li}`)}</li>
                ))}
              </ol>
            ) : (
              <ul key={key} className="my-2 ml-5 list-disc space-y-1">
                {block.items.map((item, li) => (
                  <li key={`${key}-l${li}`}>{renderInline(item, `${key}-l${li}`)}</li>
                ))}
              </ul>
            );

          case "hr":
            return <hr key={key} className="my-4 border-gray-200" />;

          default:
            return (
              <p key={key} className="my-2 whitespace-pre-wrap">
                {renderInline(block.text, key)}
              </p>
            );
        }
      })}
    </div>
  );
}
