import type { Metadata } from "next";
import { verifySession } from "@/app/lib/dal";
import ExamGuide from "@/components/exam/ExamGuide";

export const metadata: Metadata = { title: "小白须知 · 考公专项" };

export default async function ExamGuidePage() {
  await verifySession();
  return <ExamGuide />;
}
