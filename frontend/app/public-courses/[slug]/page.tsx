import type { Metadata } from "next";

import AiLearningBoard from "@/components/ai-learning/AiLearningBoard";
import { verifySession } from "@/app/lib/dal";

export const metadata: Metadata = {
  title: "公开课 · 学习小助手",
  description: "按天学习、满分过关、间隔复习",
};

export default async function PublicCourseBoardPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  await verifySession();
  const { slug } = await params;
  return <AiLearningBoard courseSlug={slug} />;
}
