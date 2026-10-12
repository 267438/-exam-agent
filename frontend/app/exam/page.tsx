import type { Metadata } from "next";
import { verifySession } from "@/app/lib/dal";
import ExamDashboard from "@/components/exam/ExamDashboard";
export const metadata: Metadata = { title: "考公专项 · 学习小助手" };
export default async function ExamPage() {
  await verifySession();
  return <ExamDashboard />;
}
