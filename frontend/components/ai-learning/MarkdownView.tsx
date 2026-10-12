"use client";

/**
 * 轻量 Markdown 渲染器（零第三方依赖）。
 *
 * 解析逻辑在 ./markdownBlocks.ts（纯函数、可独立测试），本文件只负责把块渲染成 React 元素。
 *
 * 安全约定：全部渲染为 React 元素，**不使用 dangerouslySetInnerHTML**，
 * 因此笔记正文里的任意 HTML 都会被当作纯文本转义，无 XSS 面。
 *
 * 视觉（CHG-032）：正文配色改用设计 token；引用块由蓝改中性——
 * 蓝色保留给主 CTA 与选中态。行内代码用「等宽 + 浅底」区分，不再用彩色。
 */

import { ReactNode, useMemo } from "react";

import {
  INLINE_PATTERN,
  displayHeading,
  parseMarkdown,
} from "@/components/ai-learning/markdownBlocks";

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
        <strong key={key} className="font-semibold text-ink">
          {token.slice(2, -2)}
        </strong>,
      );
    } else if (token.startsWith("`")) {
      nodes.push(
        <code key={key} className="rounded bg-subtle px-1 py-0.5 font-mono text-[0.85em] text-ink">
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
          className="text-primary hover:underline"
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
  1: "text-2xl font-semibold text-ink mt-5 mb-2",
  2: "text-xl font-semibold text-ink mt-5 mb-2",
  3: "text-lg font-semibold text-ink mt-4 mb-2",
  4: "text-base font-semibold text-ink mt-4 mb-2 pb-1 border-b border-line",
  5: "text-base font-semibold text-secondary mt-3 mb-1",
  6: "text-base font-semibold text-secondary mt-3 mb-1",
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
    <div className={`text-base leading-7 text-secondary ${className}`}>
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
                {renderInline(displayHeading(block.text), key)}
              </Tag>
            );
          }

          case "code":
            return (
              <div key={key} className="my-3 overflow-hidden rounded-lg border border-line">
                <div className="border-b border-line bg-subtle px-3 py-1">
                  <span className="font-mono text-xs tracking-wide text-muted uppercase">
                    {block.lang}
                  </span>
                </div>
                <pre className="overflow-x-auto bg-surface px-3 py-2.5 text-sm leading-relaxed">
                  <code className="font-mono text-ink">{block.lines.join("\n")}</code>
                </pre>
              </div>
            );

          case "table":
            return (
              <div key={key} className="my-3 overflow-x-auto rounded-lg border border-line">
                <table className="w-full border-collapse text-sm">
                  <thead>
                    <tr className="bg-subtle">
                      {block.header.map((cell, ci) => (
                        <th
                          key={`${key}-h${ci}`}
                          className="border-b border-line px-2.5 py-1.5 text-left font-semibold whitespace-nowrap text-secondary"
                        >
                          {renderInline(cell, `${key}-h${ci}`)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {block.rows.map((row, ri) => (
                      <tr key={`${key}-r${ri}`} className={ri % 2 ? "bg-subtle/60" : ""}>
                        {row.map((cell, ci) => (
                          <td
                            key={`${key}-r${ri}c${ci}`}
                            className="border-b border-line px-2.5 py-1.5 align-top text-secondary"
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
                className="my-3 rounded-r-lg border-l-4 border-line-strong bg-subtle px-3 py-2 text-secondary"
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
            return <hr key={key} className="my-4 border-line" />;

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
