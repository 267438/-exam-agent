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
 */

import { useState } from "react";

import MarkdownView from "@/components/ai-learning/MarkdownView";
import { GeneratedDay } from "@/types/aiLearning";

/** 各内容块的配色语义（与 LessonPanel 保持一致） */
const SECTION_STYLE: Record<string, string> = {
  review: "bg-amber-50 text-amber-700 border-amber-200",
  knowledge: "bg-blue-50 text-blue-700 border-blue-200",
  exercise: "bg-purple-50 text-purple-700 border-purple-200",
  strategy: "bg-green-50 text-green-700 border-green-200",
};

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
  interview: "面试题",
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
        <div key={block.key} className="border border-gray-200 rounded-lg">
          <div className="px-3 py-2 border-b border-gray-100 bg-gray-50 rounded-t-lg flex flex-wrap items-center gap-2">
            <span
              className={`text-[11px] px-1.5 py-0.5 rounded border ${
                SECTION_STYLE[block.type] ?? "bg-gray-50 text-gray-600 border-gray-200"
              }`}
            >
              {SECTION_LABEL[block.type] ?? block.type}
            </span>
            <span className="text-sm font-medium text-gray-800">{block.title}</span>
            {block.sub_types.length > 0 && (
              <span className="flex flex-wrap gap-1">
                {block.sub_types.map((st) => (
                  <span
                    key={st}
                    className="text-[10px] px-1.5 py-0.5 rounded bg-white border border-gray-200 text-gray-500"
                  >
                    {SUB_TYPE_LABEL[st] ?? st}
                  </span>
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
      <div className="border border-gray-200 rounded-lg">
        <div className="px-3 py-2 border-b border-gray-100 bg-gray-50 rounded-t-lg flex flex-wrap items-center justify-between gap-2">
          <span className="text-sm font-medium text-gray-800">
            📝 小测（{data.quiz.length} 题）
          </span>
          <button
            onClick={() => setShowAnswers((v) => !v)}
            className="text-xs px-2 py-1 rounded border border-gray-300 text-gray-600 hover:bg-white"
          >
            {showAnswers ? "隐藏答案与解析" : "显示答案与解析"}
          </button>
        </div>
        <div className="px-3 py-3 space-y-4">
          {!showAnswers && (
            <p className="text-[11px] text-gray-500">
              答案与解析默认隐藏——先自己判断，确认生效后再做题，门控才有意义。
            </p>
          )}
          {data.quiz.map((item, i) => (
            <div key={i} className="text-sm">
              <p className="font-medium text-gray-800 mb-2 whitespace-pre-wrap">
                {i + 1}. {item.question}
              </p>
              <ul className="space-y-1 mb-2">
                {item.options.map((opt) => (
                  <li
                    key={opt.key}
                    className={`px-2 py-1 rounded ${
                      showAnswers && opt.key === item.answer
                        ? "bg-green-50 text-green-700 font-medium"
                        : "text-gray-600"
                    }`}
                  >
                    {opt.key}. {opt.text}
                  </li>
                ))}
              </ul>
              {showAnswers && (
                <>
                  <p className="text-xs text-green-700">正确答案：{item.answer}</p>
                  {item.explanation && (
                    <p className="mt-1 text-xs text-gray-600 whitespace-pre-wrap">
                      解析：{item.explanation}
                    </p>
                  )}
                </>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
