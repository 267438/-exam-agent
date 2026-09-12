import type { Metadata } from "next";

import CourseList from "./CourseList";
import { verifySession } from "@/app/lib/dal";

// metadata 只能由 Server Component 导出，交互下沉到客户端组件 CourseList。
export const metadata: Metadata = {
  title: "自定义课程 · 个人考公 Agent",
  description: "按主题生成学习大纲，按天生成讲义与小测，答对 2 题解锁下一天",
};

export default async function CoursesPage() {
  // ★ 鉴权靠近数据源（CHG-010）：proxy.ts 只做乐观重定向，这里才是真正的服务端校验。
  await verifySession();
  return <CourseList />;
}
