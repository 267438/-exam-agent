"use client";

/**
 * 首页（CHG-052）。
 *
 * 卷首标题由 TodayTodo 按 `/api/today` 填上。
 * 模块入口在顶栏，这里不再放四张重复的卡片。
 */

import TodayTodo from "@/components/TodayTodo";

export default function HomeDashboard() {
  return <TodayTodo />;
}
