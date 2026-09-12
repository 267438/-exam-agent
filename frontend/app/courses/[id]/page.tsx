import type { Metadata } from "next";

import CourseBoard from "@/components/custom-course/CourseBoard";
import { verifySession } from "@/app/lib/dal";

export const metadata: Metadata = {
  title: "自定义课程 · 个人考公 Agent",
};

export default async function CoursePage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  // Server Component 鉴权；交互下沉到客户端 CourseBoard。
  await verifySession();
  const { id } = await params;
  return <CourseBoard courseId={Number(id)} />;
}
