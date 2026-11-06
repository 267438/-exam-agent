"use client";

/**
 * 教练提问面板（常驻左侧栏）。
 *
 * 与聊天页的区别：直接在页面内提问，并把「命中了哪些笔记段落」显式列出，
 * 便于核验回答是否有据可查（对应验收项 A4）。
 *
 * 布局约定：本组件**填满父容器高度**（flex-col），只有问答内容区内部滚动，
 * 输入框与快捷问题固定在顶部——这样左侧栏常驻、正文另起一条滚动轴，
 * 用户滑到页面任何位置都能立刻提问。
 *
 * 视觉（CHG-032）：表单与提示换用原语；命中来源的 Day 标签改中性（蓝色只留给主 CTA）。
 */

import { useEffect, useRef, useState } from "react";

import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import MarkdownView from "@/components/ai-learning/MarkdownView";
import { askLearning } from "@/services/aiLearningService";
import { AskResponse } from "@/types/aiLearning";

const AGENT_SUGGESTIONS = [
  "什么是 HNSW？和 IVF 什么区别",
  "temperature 该怎么设",
  "怎么控制工具数量",
  "余弦相似度怎么算",
];

const JAVA_SUGGESTIONS = [
  "JDK、JRE、JVM 分别是什么",
  "包装类型缓存范围是多少",
  "String 为什么不可变",
  "BigDecimal 怎么比较相等",
];

export default function AskPanel({
  onCollapse,
  courseSlug = "agent-learning",
}: {
  onCollapse?: () => void;
  courseSlug?: string;
}) {
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState("");
  const [result, setResult] = useState<AskResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const suggestions = courseSlug === "java-basics" ? JAVA_SUGGESTIONS : AGENT_SUGGESTIONS;
  const scrollRef = useRef<HTMLDivElement>(null);

  // 新回答到达时把问答区滚回顶部，从问题与回答开头读起。
  // 注意：这里直接改滚动容器的 scrollTop，不用 scrollIntoView——
  // 后者会把外层 overflow-hidden 的容器一并滚动，导致左侧栏的导航被裁掉。
  useEffect(() => {
    if (!result || !scrollRef.current) return;
    scrollRef.current.scrollTop = 0;
  }, [result]);

  const ask = async (text: string) => {
    const q = text.trim();
    if (!q || loading) return;
    setLoading(true);
    setError(null);
    setResult(null);
    setAsked(q);
    try {
      setResult(await askLearning(q, undefined, courseSlug));
    } catch (err) {
      setError(err instanceof Error ? err.message : "提问失败");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* 标题栏 */}
      <div className="flex shrink-0 items-center justify-between gap-2 px-3 py-2">
        <h2 className="text-sm font-semibold text-ink">💬 向教练提问</h2>
        {onCollapse && (
          <Button
            variant="ghost"
            size="sm"
            className="shrink-0"
            onClick={onCollapse}
            title="收起侧栏，把空间留给正文"
            aria-label="收起侧栏"
          >
            «
          </Button>
        )}
      </div>

      {/* 输入区（固定，不随回答滚动） */}
      <div className="shrink-0 px-3 pb-2">
        <div className="flex gap-1.5">
          <Input
            aria-label="向本课教练提问"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing) ask(question);
            }}
            placeholder="输入问题，回车发送…"
            className="min-w-0 flex-1"
          />          <Button
            className="shrink-0"
            disabled={!question.trim()}
            loading={loading}
            onClick={() => ask(question)}
          >
            {loading ? "检索中" : "提问"}
          </Button>
        </div>
      </div>

      {/* 快捷问题（固定） */}
      <div className="flex shrink-0 flex-wrap gap-1.5 px-3 pb-2">
        {suggestions.map((s) => (
          <button
            key={s}
            onClick={() => {
              setQuestion(s);
              ask(s);
            }}
            disabled={loading}
            title={s}
            className="max-w-full truncate rounded-full bg-subtle px-2 py-0.5 text-xs text-secondary transition-colors hover:bg-hover disabled:opacity-50"
          >
            {s}
          </button>
        ))}
      </div>

      {/* 问答内容区（唯一滚动轴） */}
      <div
        ref={scrollRef}
        className="min-h-0 flex-1 space-y-2.5 overflow-y-auto border-t border-line px-3 py-2"
      >
        {!result && !loading && !error && (
          <div className="text-xs leading-relaxed text-muted">
            <p>读不懂的地方随时问。回答只依据你的学习笔记，并会标注命中的段落来源。</p>
            <p className="mt-2">试试上面的快捷问题 →</p>
          </div>
        )}

        {error && (
          <Banner tone="danger" onDismiss={() => setError(null)}>
            <span className="break-words">{error}</span>
          </Banner>
        )}

        {loading && <p className="py-2 text-xs text-muted">正在检索学习笔记并生成回答…</p>}

        {result && (
          <>
            <div className="flex items-center justify-between gap-2">
              <span className="truncate text-xs text-muted" title={asked}>
                问：{asked}
              </span>
              <button
                onClick={() => {
                  setResult(null);
                  setQuestion("");
                }}
                className="shrink-0 text-xs text-muted transition-colors hover:text-secondary"
              >
                清空
              </button>
            </div>

            {result.retrieval_empty && (
              <Banner tone="neutral">⚠️ 未检索到相关笔记内容，回答可能不受笔记约束。</Banner>
            )}

            <div className="rounded-md bg-subtle px-2.5 py-2">
              <MarkdownView content={result.answer} />
            </div>

            <div>
              <h3 className="mb-1.5 text-xs font-medium text-secondary">
                📖 命中来源（{result.sources.length}）· 注入 {result.knowledge_chars} 字符
              </h3>
              {result.sources.length === 0 ? (
                <p className="text-xs text-muted">无</p>
              ) : (
                <ul className="space-y-1">
                  {result.sources.map((s) => (
                    <li
                      key={s.chunk_id}
                      className="rounded-md border border-line bg-surface px-2 py-1 text-xs text-secondary"
                    >
                      <div className="flex items-center gap-1.5">
                        <Badge tone="neutral" className="font-mono">
                          Day {s.day}
                        </Badge>
                        {s.is_weak && <Badge tone="amber">薄弱点</Badge>}
                        <span className="ml-auto shrink-0 text-muted">score {s.score}</span>
                      </div>
                      <p className="mt-0.5 leading-snug break-words">{s.title}</p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
