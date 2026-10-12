/**
 * 大屏展示页 `/showcase` 的静态课程路线（方案 §6.3）。
 *
 * Java 基础：取 `docs/public-courses/java-basics/day-NN.md` 头部的「主题：」。
 * Agent 课：25 天放不进右栏，取 `docs/ai-learning/ai-learning-day01.md`
 * 「完整学习路线」表格的 8 个阶段。
 *
 * 这是静态数据：原文改了路线，本文件要跟着改（校验脚本只兜底题库标题，不兜底本表）。
 */

import type { ShowcaseItem } from "./items";

export type ShowcasePathDay = {
  day: number;
  /** 行内短名，≤ 10 字 */
  label: string;
};

export type ShowcasePath = {
  slug: "java-basics" | "agent-learning";
  /** 右栏标题，如「Java 基础」 */
  title: string;
  /** 总天数行，如「12 天」 */
  totalLabel: string;
  /** null = 按天逐行列（Java 基础）；否则按阶段聚合（Agent 课） */
  days: ShowcasePathDay[] | null;
  stages: { label: string; fromDay: number; toDay: number }[] | null;
};

export const SHOWCASE_PATHS: Record<ShowcaseItem["courseSlug"], ShowcasePath> = {
  "java-basics": {
    slug: "java-basics",
    title: "Java 基础",
    totalLabel: "12 天",
    days: [
      { day: 1, label: "运行时模型" },
      { day: 2, label: "类型系统" },
      { day: 3, label: "值传递" },
      { day: 4, label: "面向对象" },
      { day: 5, label: "相等性" },
      { day: 6, label: "String" },
      { day: 7, label: "异常" },
      { day: 8, label: "static / final" },
      { day: 9, label: "泛型与通配符" },
      { day: 10, label: "浮点与金额" },
      { day: 11, label: "反射" },
      { day: 12, label: "代理与序列化" },
    ],
    stages: null,
  },
  "agent-learning": {
    slug: "agent-learning",
    title: "大模型 Agent",
    totalLabel: "25 天",
    days: null,
    stages: [
      { label: "基础概念", fromDay: 1, toDay: 3 },
      { label: "RAG", fromDay: 4, toDay: 7 },
      { label: "工具调用", fromDay: 8, toDay: 10 },
      { label: "记忆系统", fromDay: 11, toDay: 13 },
      { label: "规划", fromDay: 14, toDay: 16 },
      { label: "工作流编排", fromDay: 17, toDay: 19 },
      { label: "多 Agent", fromDay: 20, toDay: 22 },
      { label: "评估与部署", fromDay: 23, toDay: 25 },
    ],
  },
};
