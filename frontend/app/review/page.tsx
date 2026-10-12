/**
 * 错题本列表页。
 *
 * 交互在 ReviewBoard。本页只做会话校验，并把 ?due=1 传下去，
 * 避免在客户端页使用 useSearchParams（Next.js 16 需要额外 Suspense）。
 */

import type { Metadata } from "next";

import { verifySession } from "@/app/lib/dal";

import ReviewBoard from "./ReviewBoard";

export const metadata: Metadata = {
  title: "错题本 · 学习小助手",
  description: "学习错题到期后回到今日待办",
};

export default async function ReviewPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  await verifySession();
  const params = await searchParams;
  const raw = params?.due;
  const value = Array.isArray(raw) ? raw[0] : raw;
  return <ReviewBoard dueOnly={value === "1"} />;
}
