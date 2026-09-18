"use client";

/**
 * 讲义面板：按天读取（GET 只读；尚未生成时由 getLesson 触发 POST 并轮询）。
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
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Spinner from "@/components/ui/Spinner";
import { useElapsedSeconds } from "@/hooks/useElapsedSeconds";
import { useReadingGate } from "@/hooks/useReadingGate";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import { formatElapsed } from "@/lib/formatElapsed";
import { generateLesson, getLesson } from "@/services/customCourseService";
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
  const [retrying, setRetrying] = useState(false);
  const waitElapsed = useElapsedSeconds(loading);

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
        <div className="py-6 text-center">
          <p className="flex items-center justify-center gap-2 text-sm text-muted">
            <Spinner size="md" />
            {waitElapsed < 2
              ? "加载讲义…"
              : `正在生成当天讲义，已等待 ${formatElapsed(waitElapsed)}，通常需要 1～2 分钟。`}
          </p>
          {waitElapsed >= 2 && (
            <p className="mt-2 text-xs text-muted">可以离开本页，回来后会自动恢复进度。</p>
          )}
        </div>
      )}

      {error && <Banner tone="danger">{error}</Banner>}

      {!loading && lesson?.status === "failed" && (
        <div className="space-y-3">
          <Banner tone="danger">{lesson.error_message || "讲义生成失败"}</Banner>
          <Button
            size="sm"
            loading={retrying}
            onClick={() => {
              setRetrying(true);
              setError(null);
              void generateLesson(courseId, day)
                .then(() => getLesson(courseId, day))
                .then(setLesson)
                .catch((err) =>
                  setError(err instanceof Error ? err.message : "重新生成失败"),
                )
                .finally(() => setRetrying(false));
            }}
          >
            重新生成讲义
          </Button>
        </div>
      )}

      {!loading && lesson && lesson.status === "ready" && (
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
