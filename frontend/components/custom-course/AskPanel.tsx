"use client";

/**
 * 本课提问面板（常驻左侧栏）。
 *
 * 走 SSE（与 /api/ai-learning/ask/stream 同格式）：
 * 首包 `{"sources": [...]}` → `{"text": "..."}` → `[DONE]`，出错 `{"error": "..."}`。
 *
 * 布局约定：填满父容器高度，只有问答内容区内部滚动。
 *
 * 视觉（CHG-032）：表单与提示换用原语；命中来源的标签改中性（蓝色只留给主 CTA）。
 */

import { useEffect, useRef, useState } from "react";

import MarkdownView from "@/components/ai-learning/MarkdownView";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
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
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex shrink-0 items-center justify-between gap-2 px-3 py-2">
        <h2 className="text-sm font-semibold text-ink">💬 向本课提问</h2>
        {onCollapse && (
          <Button
            variant="ghost"
            size="sm"
            className="shrink-0"
            onClick={onCollapse}
            title="收起侧栏"
            aria-label="收起侧栏"
          >
            «
          </Button>
        )}
      </div>

      <div className="shrink-0 px-3 pb-2">
        <div className="flex gap-1.5">
          <Input
            aria-label="向本课教练提问"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.nativeEvent.isComposing) ask(question);
            }}
            placeholder="问本课内容，回车发送…"
            className="min-w-0 flex-1"
          />
          <Button
            className="shrink-0"
            disabled={!question.trim()}
            loading={loading}
            onClick={() => ask(question)}
          >
            {loading ? "回答中" : "提问"}
          </Button>
        </div>
      </div>

      <div
        ref={scrollRef}
        className="min-h-0 flex-1 space-y-2.5 overflow-y-auto border-t border-line px-3 py-2"
      >
        {!answer && !loading && !error && (
          <div className="text-xs leading-relaxed text-muted">
            <p>只依据本课资料与已生成讲义回答，并会标注命中来源；不会提前讲授未解锁天数。</p>
          </div>
        )}

        {error && (
          <Banner tone="danger" onDismiss={() => setError(null)}>
            <span className="break-words">{error}</span>
          </Banner>
        )}

        {asked && (
          <span className="block truncate text-xs text-muted" title={asked}>
            问：{asked}
          </span>
        )}

        {loading && !answer && (
          <p className="py-2 text-xs text-muted">正在检索本课内容并生成回答…</p>
        )}

        {answer && (
          <>
            <div className="rounded-md bg-subtle px-2.5 py-2">
              <MarkdownView content={answer} />
            </div>

            <div>
              <h3 className="mb-1.5 text-xs font-medium text-secondary">
                📖 命中来源（{sources.length}）
              </h3>
              {sources.length === 0 ? (
                <p className="text-xs text-muted">无</p>
              ) : (
                <ul className="space-y-1">
                  {sources.map((s) => (
                    <li
                      key={s.chunk_id}
                      className="rounded-md border border-line bg-surface px-2 py-1 text-xs text-secondary"
                    >
                      <div className="flex items-center gap-1.5">
                        <Badge tone="neutral" className="font-mono">
                          {s.day ? `Day ${s.day}` : "资料"}
                        </Badge>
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
