import type { Metadata } from "next";

import AiLearningBoard from "@/components/ai-learning/AiLearningBoard";
import { verifySession } from "@/app/lib/dal";

// metadata 只能由 Server Component 导出，故本页保持为 Server Component，
// 交互部分下沉到客户端组件 AiLearningBoard。
export const metadata: Metadata = {
  title: "大模型学习 · 学习小助手",
  description: "25 天大模型 Agent 进阶路线：检索增强问答、小测判分与间隔复习",
};

export default async function AiLearningPage() {
  // ★ 鉴权靠近数据源（CHG-010）。proxy.ts 只做乐观重定向，
  // 这里才是真正的服务端校验；未登录会 redirect 到 /login。
  // 当前用户名由 AiLearningBoard 内部经 /api/auth/me 回显
  //（该看板的根容器是 h-screen overflow-hidden，
  //  上方再插一条固定高度的 header 会把正文挤出视口）。
  await verifySession();

  return <AiLearningBoard courseSlug="agent-learning" />;
}
