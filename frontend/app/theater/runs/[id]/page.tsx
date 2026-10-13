import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { verifySession } from "@/app/lib/dal";
import Investigation from "@/components/theater/Investigation";

export const metadata: Metadata = { title: "调查现场 · 学习小助手" };

export default async function TheaterRunPage({ params }: { params: Promise<{ id: string }> }) {
  const session = await verifySession();
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/i.test(id)) notFound();
  return <Investigation key={id} runId={id} userId={session.sub} />;
}
