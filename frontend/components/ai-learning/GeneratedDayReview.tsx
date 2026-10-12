"use client";

/**
 * 生成内容审阅视图：把「按需生成」的某一天内容以只读方式完整展开。
 *
 * ⚠️ 小测的 `answer` 与 `explanation` **只返回给本人审阅**，不会进入题库
 * （题库 chunk 的原文不含答案，与平台课程行为一致）。
 *
 * ⚠️ 答案解析**默认折叠**：审阅人就是考生本人，若一展开就看到答案，
 * 「3 题全对才进入下一 Day」的门控对生成日几乎失效。
 * 建议流程是「先核质量 → 确认生效 → 再学 → 再测」，看完再按需展开答案。
 *
 * 布局约定（AGENTS.md 第 6 条 / CHG-009）：本组件**不引入页面级滚动容器**，
 * 滚动一律交给 /ai-learning 的 main。
 *
 * 视觉（CHG-032）：改成 Card/token；内容块标签统一中性灰（蓝色只留给主 CTA）。
 */

import { useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import MarkdownView from "@/components/ai-learning/MarkdownView";
import { knowledgePointMark } from "@/lib/knowledgePointMark";
import { GeneratedDay } from "@/types/aiLearning";

const SECTION_LABEL: Record<string, string> = {
  review: "复习衔接",
  knowledge: "知识点",
  exercise: "动手练习",
  strategy: "学习策略",
};

/** 知识点子锚点的中文名 */
const SUB_TYPE_LABEL: Record<string, string> = {
  concept: "概念",
  scenario: "应用场景",
  interview: "常见问题",
  terms: "术语",
  tool: "动手",
};

export default function GeneratedDayReview({ data }: { data: GeneratedDay }) {
  /** 答案解析默认折叠，避免审阅时先看到答案而让「3 题全对」的门控失效 */
  const [showAnswers, setShowAnswers] = useState(false);

  /** 按笔记阅读顺序摊平：复习 → 知识点 → 练习 → 策略 */
  const blocks = [
    ...data.review.map((b, i) => ({ ...b, type: "review", sub_types: [] as string[], key: `r${i}` })),
    ...data.knowledge.map((b, i) => ({
      ...b,
      type: "knowledge",
      key: `k${i}`,
    })),
    ...data.exercise.map((b, i) => ({ ...b, type: "exercise", sub_types: [] as string[], key: `e${i}` })),
    ...data.strategy.map((b, i) => ({ ...b, type: "strategy", sub_types: [] as string[], key: `s${i}` })),
  ];

  return (
    <div className="space-y-2">
      {blocks.map((block) => (
        <div key={block.key} className="overflow-hidden rounded-lg border border-line">
          <div className="flex flex-wrap items-center gap-2 border-b border-line bg-subtle px-3 py-2">
            <Badge tone="neutral">{SECTION_LABEL[block.type] ?? block.type}</Badge>
            <span className="text-sm font-medium text-ink">{block.title}</span>
            {block.sub_types.length > 0 && (
              <span className="flex flex-wrap gap-1">
                {block.sub_types.map((st) => (
                  <Badge key={st} tone="neutral">
                    {SUB_TYPE_LABEL[st] ?? st}
                  </Badge>
                ))}
              </span>
            )}
          </div>
          <div className="px-3 py-3">
            <MarkdownView content={block.content} />
          </div>
        </div>
      ))}

      {/* 小测：审阅时需要看到答案与解析,便于人工把关；但默认折叠 */}
      <div className="overflow-hidden rounded-lg border border-line">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-subtle px-3 py-2">
          <span className="text-sm font-medium text-ink">📝 小测（{data.quiz.length} 题）</span>
          <Button variant="secondary" size="sm" onClick={() => setShowAnswers((v) => !v)}>
            {showAnswers ? "隐藏答案与解析" : "显示答案与解析"}
          </Button>
        </div>
        <div className="space-y-4 px-3 py-3">
          {!showAnswers && (
            <p className="text-xs text-secondary">
              答案与解析默认隐藏——先自己判断，确认生效后再做题，门控才有意义。
            </p>
          )}
          {data.quiz.map((item, i) => {
            const point = knowledgePointMark(data.knowledge[i]?.title, i + 1);
            return (
              <div key={i} className="text-sm">
                <div className="mb-2 flex flex-wrap items-center gap-2">
                  <Badge tone="neutral" className="font-mono">
                    第 {i + 1} 题
                  </Badge>
                  <Badge tone="neutral">{point.label}</Badge>
                  {point.name && <span className="text-xs text-secondary">{point.name}</span>}
                </div>
                <p className="mb-2 font-medium whitespace-pre-wrap text-ink">{item.question}</p>
                <ul className="mb-2 space-y-1">
                  {item.options.map((opt) => (
                    <li
                      key={opt.key}
                      className={`rounded px-2 py-1 ${
                        showAnswers && opt.key === item.answer
                          ? "bg-success-subtle font-medium text-success-strong"
                          : "text-secondary"
                      }`}
                    >
                      {opt.key}. {opt.text}
                    </li>
                  ))}
                </ul>
                {showAnswers && (
                  <>
                    <p className="text-xs text-success-strong">正确答案：{item.answer}</p>
                    {item.explanation && (
                      <p className="mt-1 text-xs whitespace-pre-wrap text-secondary">
                        解析：{item.explanation}
                      </p>
                    )}
                  </>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
