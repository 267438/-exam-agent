import type { Metadata } from "next";
import "./globals.css";

import AppShell from "@/components/layout/AppShell";
import { backgroundBootScript } from "@/lib/backgrounds";

export const metadata: Metadata = {
  title: "学习小助手",
  description: "按天学完一门课。公开课打开就能学，也可以用主题再开一门。",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  // 首屏脚本会在水合前写上 data-bg 和背景变量，所以 html 关掉这一层的水合警告。
  return (
    <html lang="zh-CN" className="h-full antialiased" suppressHydrationWarning>
      {/* 全局骨架（顶栏 + 内容区）在客户端组件里按路由形态切换模式；
          本组件保持 Server Component，metadata 导出能力不受影响（D11）。 */}
      <body className="min-h-full flex flex-col">
        {/* 绘制前写上本机选的背景，避免刷新时先闪默认水墨 */}
        <script dangerouslySetInnerHTML={{ __html: backgroundBootScript() }} />
        <AppShell>{children}</AppShell>
      </body>
    </html>
  );
}
