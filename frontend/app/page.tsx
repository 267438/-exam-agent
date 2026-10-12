import type { Metadata } from "next";

import HomeDashboard from "@/components/HomeDashboard";
import { verifySession } from "@/app/lib/dal";

// metadata 只能由 Server Component 导出，交互部分下沉到客户端组件 HomeDashboard。
export const metadata: Metadata = {
  title: "首页 · 学习小助手",
  description: "用一个主题开课，按天学习",
};

export default async function Home() {
  // ★ 鉴权靠近数据源（CHG-010）：此前 `/` 无条件重定向到 /ai-learning，
  // 改为真正的首页仪表盘后同样需要服务端校验。
  await verifySession();
  return <HomeDashboard />;
}
