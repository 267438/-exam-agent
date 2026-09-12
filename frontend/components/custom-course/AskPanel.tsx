"use client";

/**
 * 本课提问面板（常驻左侧栏）。
 *
 * 走 SSE（与 /api/ai-learning/ask/stream 同格式）：
 * 首包 `{"sources": [...]}` → `{"text": "..."}` → `[DONE]`，出错 `{"error": "..."}`。
 *
 * 布局约定：填满父容器高度，只有问答内容区内部滚动。
 */

import { useEffect, useRef, useState } from "react";

import MarkdownView from "@/components/ai-learning/MarkdownView";
import { askCourse } from "@/services/customCourseService";
import { CustomCourseSource } from "@/types/customCourse";

export default function AskPanel({
  courseId,
  onCollapse,
}: {
  courseId: number;
  onCollapse?: () => void;
}) {
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState("");
  const [answer, setAnswer] = useState("");
  const [sources, setSources] = useState<CustomCourseSource[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!answer || !scrollRef.current) return;
    scrollRef.current.scrollTop = 0;
  }, [answer]);

  const ask = async (text: string) => {
    const q = text.trim();
    if (!q || loading) return;
    setLoading(true);
    setError(null);
    setAnswer("");
    setSources([]);
    setAsked(q);
    try {
      const response = await askCourse(courseId, q);
      const reader = response.body?.getReader();
      if (!reader) throw new Error("无法读取响应流");

      const decoder = new TextDecoder();
      let buffer = "";
      let acc = "";
      let finished = false;

      while (!finished) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";

        for (const part of parts) {
          const line = part.trim();
          if (!line.startsWith("data: ")) continue;
          const data = line.slice(6);
          if (data === "[DONE]") {
            finished = true;
            break;
          }
          let parsed: { sources?: CustomCourseSource[]; text?: string; error?: string };
          try {
            parsed = JSON.parse(data);
          } catch {
            continue;
          }
          if (parsed.error) {
            setError(parsed.error);
            finished = true;
            break;
          }
          if (parsed.sources) setSources(parsed.sources);
          if (parsed.text) {
            acc += parsed.text;
            setAnswer(acc);
          }
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "提问失败");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="flex items-center justify-between gap-2 px-3 py-2 shrink-0">
        <h2 className="text-sm font-semibold text-gray-800">💬 向本课提问</h2>
        {onCollapse && (
          <button
            onClick={onCollapse}
            title="收起侧栏"
            className="shrink-0 w-6 h-6 flex items-center justify-center rounded text-gray-400 hover:text-gray-600 hover:bg-gray-100"
          >
            «
          </button>
        )}
      </div>

      <div className="px-3 pb-2 shrink-0">
        <div className="flex gap-1.5">
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing) ask(question);
            }}
            placeholder="问本课内容，回车发送…"
            className="flex-1 min-w-0 px-2.5 py-1.5 border border-gray-300 rounded-lg text-xs focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <button
            onClick={() => ask(question)}
            disabled={loading || !question.trim()}
            className="shrink-0 px-3 py-1.5 bg-blue-600 text-white rounded-lg text-xs hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {loading ? "回答中" : "提问"}
          </button>
        </div>
      </div>

      <div
        ref={scrollRef}
        className="flex-1 min-h-0 overflow-y-auto px-3 py-2 border-t border-gray-100 space-y-2.5"
      >
        {!answer && !loading && !error && (
          <div className="text-xs text-gray-400 leading-relaxed">
            <p>只依据本课资料与已生成讲义回答，并会标注命中来源；不会提前讲授未解锁天数。</p>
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

        {asked && (
          <span className="block text-[11px] text-gray-400 truncate" title={asked}>
            问：{asked}
          </span>
        )}

        {loading && !answer && (
          <p className="text-xs text-gray-400 py-2">正在检索本课内容并生成回答…</p>
        )}

        {answer && (
          <>
            <div className="bg-gray-50 rounded-lg px-2.5 py-2">
              <MarkdownView content={answer} />
            </div>

            <div>
              <h3 className="text-[11px] font-medium text-gray-600 mb-1.5">
                📖 命中来源（{sources.length}）
              </h3>
              {sources.length === 0 ? (
                <p className="text-[11px] text-gray-400">无</p>
              ) : (
                <ul className="space-y-1">
                  {sources.map((s) => (
                    <li
                      key={s.chunk_id}
                      className="text-[11px] text-gray-600 bg-white border border-gray-200 rounded px-2 py-1"
                    >
                      <div className="flex items-center gap-1.5">
                        <span className="shrink-0 font-mono px-1 py-0.5 rounded bg-blue-100 text-blue-700">
                          {s.day ? `Day ${s.day}` : "资料"}
                        </span>
                        <span className="ml-auto shrink-0 text-gray-400">score {s.score}</span>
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
