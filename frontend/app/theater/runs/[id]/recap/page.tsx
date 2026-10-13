import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { verifySession } from "@/app/lib/dal";
import RecapView from "@/components/theater/RecapView";

export const metadata: Metadata = { title: "案件复盘 · 学习小助手" };

export default async function TheaterRecapPage({ params }: { params: Promise<{ id: string }> }) {
  await verifySession();
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/i.test(id)) notFound();
  return <RecapView key={id} runId={id} />;
}
