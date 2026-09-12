import type { Metadata } from "next";

import NewCourseForm from "./NewCourseForm";
import { verifySession } from "@/app/lib/dal";

export const metadata: Metadata = {
  title: "新建自定义课程 · 个人考公 Agent",
  description: "输入主题与可选资料，生成分天学习大纲",
};

export default async function NewCoursePage() {
  await verifySession();
  return <NewCourseForm />;
}
