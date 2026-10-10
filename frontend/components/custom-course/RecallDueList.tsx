"use client";

/**
 * 自建课已到期的已掌握点。
 *
 * 先显示题干，点「看答案」再显示交卷时记下的正确答案。
 * 「还记得」「没记住」各记一笔；成功后该项离开今天的列表
 * （还记得排到更晚，没记住留到明天）。
 */

import { useEffect, useState } from "react";

import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import { completeRecall, listDueRecalls } from "@/services/customCourseService";
import type { CourseRecallItem } from "@/types/customCourse";

export default function RecallDueList({ courseId }: { courseId: number }) {
  const [items, setItems] = useState<CourseRecallItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [revealed, setRevealed] = useState<Record<number, boolean>>({});
  const [pendingId, setPendingId] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    listDueRecalls(courseId)
      .then((data) => {
        if (!cancelled) setItems(data.items);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setItems([]);
          setError(err instanceof Error ? err.message : "获取已掌握的点失败");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [courseId]);

  const mark = async (item: CourseRecallItem, remembered: boolean) => {
    setError(null);
    setPendingId(item.id);
    try {
      await completeRecall(courseId, item.id, remembered);
      setItems((prev) => (prev ?? []).filter((row) => row.id !== item.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "记录复习结果失败");
    } finally {
      setPendingId(null);
    }
  };

  return (
    <Card title="到期回忆" className="reader-panel">
      {error && (
        <Banner tone="danger" className="mb-3">
          {error}
        </Banner>
      )}
      {!error && items == null && <p className="py-5 text-sm text-secondary">正在读取到期回忆…</p>}
      {!error && items?.length === 0 && <p className="py-5 text-sm text-secondary">今天没有到期的已掌握点。小测答对的题会在到期后回到这里。</p>}
      {items && items.length > 0 && (
        <ol className="space-y-3">
          {items.map((item) => {
            const busy = pendingId === item.id;
            return (
              <li key={item.id} className="rounded-lg border border-line p-3">
                <p className="mb-1 text-xs text-muted">
                  Day {item.day} · 第 {item.question_index} 题
                </p>
                <p className="mb-3 text-[15px] leading-7 whitespace-pre-wrap text-ink">
                  {item.question}
                </p>
                {revealed[item.id] ? (
                  <p className="mb-3 text-sm text-secondary">正确答案：{item.answer}</p>
                ) : null}
                <div className="flex flex-wrap gap-2">
                  {!revealed[item.id] && (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => setRevealed((prev) => ({ ...prev, [item.id]: true }))}
                    >
                      看答案
                    </Button>
                  )}
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={busy}
                    onClick={() => {
                      void mark(item, true);
                    }}
                  >
                    还记得
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={busy}
                    onClick={() => {
                      void mark(item, false);
                    }}
                  >
                    没记住
                  </Button>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </Card>
  );
}
