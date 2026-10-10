import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { verifySession } from "@/app/lib/dal";
import ExamTaskBoard from "@/components/exam/ExamTaskBoard";
export const metadata: Metadata = { title: "专项训练 · 学习小助手" };
export default async function TaskPage({ params }: { params: Promise<{ id: string }> }) {
  const session = await verifySession();
  const { id } = await params;
  if (!/^\d+$/.test(id) || !Number.isSafeInteger(Number(id))) notFound();
  return <ExamTaskBoard key={id} taskId={Number(id)} userId={session.sub} />;
}
