import type { Metadata } from "next";
import "./globals.css";

import AppShell from "@/components/layout/AppShell";

export const metadata: Metadata = {
  title: "学习小助手",
  description: "按天学完一门课。公开课打开就能学，也可以用主题再开一门。",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN" className="h-full antialiased">
      {/* 全局骨架（顶栏 + 内容区）在客户端组件里按路由形态切换模式；
          本组件保持 Server Component，metadata 导出能力不受影响（D11）。 */}
      <body className="min-h-full flex flex-col">
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
