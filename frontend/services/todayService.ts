/**
 * 首页「今日待办」服务（CHG-037）。
 *
 * 一次请求拿全「今天该做什么」；后端返回语义化 kind + 事实，href 由组件映射。
 */

import { requestJson } from "@/services/http";
import type { TodayResponse } from "@/types/today";

/** 获取今日待办聚合数据（★ 后端为纯只读端点）。 */
export async function getToday(): Promise<TodayResponse> {
  return requestJson<TodayResponse>("today", {
    fallbackMessage: "获取今日待办失败",
  });
}
