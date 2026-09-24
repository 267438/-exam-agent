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

import { useEffect, useMemo, useState } from "react";

import MarkdownView from "@/components/ai-learning/MarkdownView";
import { ReadingGateBadge } from "@/components/learning/ReadingGate";
import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import ConfirmModal from "@/components/ui/ConfirmModal";
import Spinner from "@/components/ui/Spinner";
import { useElapsedSeconds } from "@/hooks/useElapsedSeconds";
import { useReadingGate } from "@/hooks/useReadingGate";
import type { ReadingGateState } from "@/hooks/useReadingGate";
import { formatElapsed } from "@/lib/formatElapsed";
import { countReadableChars, customReadingGateKey } from "@/lib/readingGate";
import { generateLesson, getLesson, regenerateLesson } from "@/services/customCourseService";
import { CourseLesson } from "@/types/customCourse";

export default function LessonPanel({
  courseId,
  day,
  maxUnlockedDay,
  currentDay,
  onGateUpdate,
  onRegenerated,
}: {
  courseId: number;
  day: number;
  /** 已通过的最大天数：day <= maxUnlockedDay 视为复习，不设门禁 */
  maxUnlockedDay?: number;
  /** 当前学习天：只有这一天显示「整单重生成」 */
  currentDay?: number;
  /** 阅读门禁状态上报（CHG-030） */
  onGateUpdate?: (day: number, gate: ReadingGateState) => void;
  /** 重生成成功：宿主须重挂讲义/小测 */
  onRegenerated?: () => void;
}) {
  const [lesson, setLesson] = useState<CourseLesson | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const [confirmRegen, setConfirmRegen] = useState(false);
  const [regenBusy, setRegenBusy] = useState(false);
  const waitElapsed = useElapsedSeconds(loading);

  useEffect(() => {
    let cancelled = false;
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

  // ==================== 阅读门禁（CHG-030 / CHG-047）====================
  /**
   * 门禁估时用的可读字数（CHG-047）：剥掉 Markdown 记号后计数，
   * 与公开课使用同一量纲（此前直接用 `lesson_markdown.length`，含 # 与空白）。
   */
  const readableChars = useMemo(
    () => (lesson ? countReadableChars(lesson.lesson_markdown) : 0),
    [lesson],
  );
  const gated =
    !!lesson &&
    lesson.status === "ready" &&
    readableChars > 0 &&
    day > (maxUnlockedDay ?? 0);
  const { state, contentRef } = useReadingGate(
    `${courseId}-${day}`,
    gated ? readableChars : 0,
    !gated,
    { storageKey: customReadingGateKey(courseId, day) },
  );
  useEffect(() => {
    if (!gated) return;
    onGateUpdate?.(day, state);
  }, [gated, day, onGateUpdate, state]);

  return (
    <>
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
          {(lesson.prior_misses ?? []).length > 0 && (
            <div className="mb-4 rounded-lg border border-line bg-subtle px-3 py-2.5">
              <p className="mb-1 text-xs font-medium text-ink">上一天没稳住的点</p>
              <ul className="ml-4 list-disc space-y-0.5 text-xs text-secondary">
                {(lesson.prior_misses ?? []).map((item, index) => (
                  <li key={index}>{item.question}</li>
                ))}
              </ul>
            </div>
          )}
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
          <div ref={contentRef}>
            <MarkdownView content={lesson.lesson_markdown} />
          </div>
          {gated ? (
            <ReadingGateBadge gate={state} />
          ) : (
            <p className="mt-4 text-xs text-muted">
              读完后请在下方「📝 小测」完成练习 — 答对 2 题即可进入下一天，未答对 2 题留在今天。
            </p>
          )}
          {currentDay === day && (
            <div className="mt-4">
              <Button
                variant="secondary"
                size="sm"
                loading={regenBusy}
                onClick={() => setConfirmRegen(true)}
              >
                重新生成本日讲义
              </Button>
            </div>
          )}
        </>
      )}
    </Card>
      <ConfirmModal
        open={confirmRegen}
        title="重新生成本日讲义？"
        confirmText="重新生成"
        confirmVariant="danger"
        loading={regenBusy}
        onCancel={() => {
          if (!regenBusy) setConfirmRegen(false);
        }}
        onConfirm={() => {
          setRegenBusy(true);
          setError(null);
          void regenerateLesson(courseId, day)
            .then((data) => {
              setLesson(data);
              setConfirmRegen(false);
              onRegenerated?.();
            })
            .catch((err) =>
              setError(err instanceof Error ? err.message : "重新生成讲义失败"),
            )
            .finally(() => setRegenBusy(false));
        }}
      >
        <p>
          会整份重写 Day {day} 的讲义与小测。若你已经做过本日小测，成绩会被清空，需要重做。
          失败时旧讲义保留。
        </p>
      </ConfirmModal>
    </>
  );
}
