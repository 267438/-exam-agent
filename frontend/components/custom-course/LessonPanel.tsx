"use client";

/**
 * 讲义面板：按天读取（首次触发同步生成，可能 10–40s）。
 *
 * 复用平台课的 MarkdownView；不改其解析行为。
 *
 * CHG-030：接入阅读门禁——「未通过的当前学习天」须在读满预计时长
 * 并滑动到底部后，小测面板才显示题目；门禁状态经 `onGateUpdate`
 * 上报给看板。已通过的天（复习回看）不设门禁。
 *
 * 视觉（CHG-032）：换 Card / Badge / Banner + token。
 */

import { useEffect, useState } from "react";

import MarkdownView from "@/components/ai-learning/MarkdownView";
import { ReadingGateBadge } from "@/components/learning/ReadingGate";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Card from "@/components/ui/Card";
import Spinner from "@/components/ui/Spinner";
import { useReadingGate } from "@/hooks/useReadingGate";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import { getLesson } from "@/services/customCourseService";
import { CourseLesson } from "@/types/customCourse";

export default function LessonPanel({
  courseId,
  day,
  maxUnlockedDay,
  onGateUpdate,
}: {
  courseId: number;
  day: number;
  /** 已通过的最大天数：day <= maxUnlockedDay 视为复习，不设门禁 */
  maxUnlockedDay?: number;
  /** 阅读门禁状态上报（CHG-030） */
  onGateUpdate?: (day: number, gate: ReadingGateState) => void;
}) {
  const [lesson, setLesson] = useState<CourseLesson | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setLesson(null);
    getLesson(courseId, day)
      .then((data) => {
        if (!cancelled) setLesson(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "获取讲义失败");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [courseId, day]);

  // ==================== 阅读门禁（CHG-030）====================
  const gated =
    !!lesson &&
    lesson.status === "ready" &&
    lesson.lesson_markdown.length > 0 &&
    day > (maxUnlockedDay ?? 0);
  const gate = useReadingGate(
    `${courseId}-${day}`,
    gated ? lesson.lesson_markdown.length : 0,
    !gated,
  );
  const { unlocked, dwellSeconds, dwellDone, scrollProgress, reachedBottom } = gate;
  const requiredSeconds = gate.requiredSeconds;
  useEffect(() => {
    if (!gated) return;
    onGateUpdate?.(day, {
      requiredSeconds,
      dwellSeconds,
      dwellDone,
      scrollProgress,
      reachedBottom,
      unlocked,
    });
  }, [
    gated,
    day,
    onGateUpdate,
    requiredSeconds,
    dwellSeconds,
    dwellDone,
    scrollProgress,
    reachedBottom,
    unlocked,
  ]);

  return (
    <Card title={`📖 Day ${day} 讲义${lesson?.day_title ? ` · ${lesson.day_title}` : ""}`}>
      {loading && (
        <p className="flex items-center justify-center gap-2 py-6 text-sm text-muted">
          <Spinner size="md" />
          正在生成当天讲义，请稍候…
        </p>
      )}

      {error && <Banner tone="danger">{error}</Banner>}

      {!loading && lesson && (
        <>
          {lesson.knowledge_points.length > 0 && (
            <div className="mb-4 flex flex-wrap gap-1.5">
              {lesson.knowledge_points.map((k, i) => (
                <Badge key={i} tone="neutral">
                  {k}
                </Badge>
              ))}
            </div>
          )}
          {/* 门禁容器：滚动进度按本元素底部是否进入视口测算 */}
          <div ref={gate.contentRef}>
            <MarkdownView content={lesson.lesson_markdown} />
          </div>
          {gated ? (
            <ReadingGateBadge gate={gate} />
          ) : (
            <p className="mt-4 text-xs text-muted">
              读完后请在下方「📝 小测」完成练习 — 答对 2 题即可进入下一天。
            </p>
          )}
        </>
      )}
    </Card>
  );
}
