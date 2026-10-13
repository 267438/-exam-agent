import type { Metadata } from "next";

import { verifySession } from "@/app/lib/dal";
import TheaterHistory from "@/components/theater/TheaterHistory";

export const metadata: Metadata = { title: "我的复盘 · 学习小助手" };

export default async function TheaterHistoryPage() {
  await verifySession();
  return <TheaterHistory />;
}
