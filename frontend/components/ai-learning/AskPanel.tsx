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
 */

import { useEffect, useRef, useState } from "react";

import MarkdownView from "@/components/ai-learning/MarkdownView";
import { askLearning } from "@/services/aiLearningService";
import { AskResponse } from "@/types/aiLearning";

/** 快捷问题 */
const SUGGESTIONS = [
  "什么是 HNSW？和 IVF 什么区别",
  "temperature 该怎么设",
  "怎么控制工具数量",
  "余弦相似度怎么算",
];

export default function AskPanel({ onCollapse }: { onCollapse?: () => void }) {
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState("");
  const [result, setResult] = useState<AskResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
      setResult(await askLearning(q));
    } catch (err) {
      setError(err instanceof Error ? err.message : "提问失败");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex flex-col h-full min-h-0">
      {/* 标题栏 */}
      <div className="flex items-center justify-between gap-2 px-3 py-2 shrink-0">
        <h2 className="text-sm font-semibold text-gray-800">💬 向教练提问</h2>
        {onCollapse && (
          <button
            onClick={onCollapse}
            title="收起侧栏，把空间留给正文"
            className="shrink-0 w-6 h-6 flex items-center justify-center rounded text-gray-400 hover:text-gray-600 hover:bg-gray-100 transition-colors"
          >
            «
          </button>
        )}
      </div>

      {/* 输入区（固定，不随回答滚动） */}
      <div className="px-3 pb-2 shrink-0">
        <div className="flex gap-1.5">
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing) ask(question);
            }}
            placeholder="输入问题，回车发送…"
            className="flex-1 min-w-0 px-2.5 py-1.5 border border-gray-300 rounded-lg text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <button
            onClick={() => ask(question)}
            disabled={loading || !question.trim()}
            className="shrink-0 px-3 py-1.5 bg-blue-600 text-white rounded-lg text-xs hover:bg-blue-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {loading ? "检索中" : "提问"}
          </button>
        </div>
      </div>

      {/* 快捷问题（固定） */}
      <div className="px-3 pb-2 shrink-0 flex flex-wrap gap-1.5">
        {SUGGESTIONS.map((s) => (
          <button
            key={s}
            onClick={() => {
              setQuestion(s);
              ask(s);
            }}
            disabled={loading}
            title={s}
            className="text-[11px] px-2 py-0.5 rounded-full bg-gray-100 text-gray-600 hover:bg-gray-200 transition-colors disabled:opacity-50 max-w-full truncate"
          >
            {s}
          </button>
        ))}
      </div>

      {/* 问答内容区（唯一滚动轴） */}
      <div
        ref={scrollRef}
        className="flex-1 min-h-0 overflow-y-auto px-3 py-2 border-t border-gray-100 space-y-2.5"
      >
        {!result && !loading && !error && (
          <div className="text-xs text-gray-400 leading-relaxed">
            <p>读不懂的地方随时问。回答只依据你的学习笔记，并会标注命中的段落来源。</p>
            <p className="mt-2 text-gray-300">试试上面的快捷问题 →</p>
          </div>
        )}

        {error && (
          <div className="flex items-start justify-between gap-2 text-xs bg-red-50 border border-red-200 text-red-600 rounded-lg px-2.5 py-2">
            <span className="min-w-0 break-words">❌ {error}</span>
            <button onClick={() => setError(null)} className="shrink-0">
              ×
            </button>
          </div>
        )}

        {loading && (
          <p className="text-xs text-gray-400 py-2">正在检索学习笔记并生成回答…</p>
        )}

        {result && (
          <>
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] text-gray-400 truncate" title={asked}>
                问：{asked}
              </span>
              <button
                onClick={() => {
                  setResult(null);
                  setQuestion("");
                }}
                className="shrink-0 text-[11px] text-gray-400 hover:text-gray-600"
              >
                清空
              </button>
            </div>

            {result.retrieval_empty && (
              <p className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5">
                ⚠️ 未检索到相关笔记内容，回答可能不受笔记约束。
              </p>
            )}

            <div className="bg-gray-50 rounded-lg px-2.5 py-2">
              <MarkdownView content={result.answer} />
            </div>

            <div>
              <h3 className="text-[11px] font-medium text-gray-600 mb-1.5">
                📖 命中来源（{result.sources.length}）· 注入 {result.knowledge_chars} 字符
              </h3>
              {result.sources.length === 0 ? (
                <p className="text-[11px] text-gray-400">无</p>
              ) : (
                <ul className="space-y-1">
                  {result.sources.map((s) => (
                    <li
                      key={s.chunk_id}
                      className="text-[11px] text-gray-600 bg-white border border-gray-200 rounded px-2 py-1"
                    >
                      <div className="flex items-center gap-1.5">
                        <span className="shrink-0 font-mono px-1 py-0.5 rounded bg-blue-100 text-blue-700">
                          Day {s.day}
                        </span>
                        {s.is_weak && (
                          <span className="shrink-0 px-1 py-0.5 rounded bg-orange-100 text-orange-700">
                            薄弱点
                          </span>
                        )}
                        <span className="ml-auto shrink-0 text-gray-400">
                          score {s.score}
                        </span>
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
