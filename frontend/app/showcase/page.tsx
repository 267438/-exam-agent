import type { Metadata } from "next";

import ShowcaseScreen from "@/components/showcase/ShowcaseScreen";

// 免登录公共页（见 docs/specs/2026-09-23-showcase-design.md §7）：
// proxy.ts 放行本路径，AppShell 的 BARE_ROUTES 不挂顶栏与 AuthProvider。
// ★ 不调 verifySession()——公共屏幕上没有身份。
export const metadata: Metadata = {
  title: "学习小助手",
  description: "每天一讲，扫码从第 1 天学起",
  robots: { index: false, follow: false },
};

export default function ShowcasePage() {
  return <ShowcaseScreen />;
}
