/**
 * 登录页（Server Component 外壳）—— CHG-010
 *
 * 由服务端解析 `?next=` 并传给客户端表单：
 * 客户端表单因此无需 `useSearchParams()`，避免 Next.js 16 在静态预渲染时
 * 报 missing-suspense-with-csr-bailout。
 *
 * 视觉（CHG-032）：居中卡片布局，使用设计 token 与原语；
 * 本页不进 AppShell（AppShell 对 /login、/register 直接放行 children）。
 */

import type { Metadata } from "next";

import LoginForm from "@/components/LoginForm";
import LoginOrnaments from "@/components/LoginOrnaments";
import Card from "@/components/ui/Card";

export const metadata: Metadata = {
  title: "登录 · 学习小助手",
  description: "按天学完一门课。公开课打开就能学，也可以用主题再开一门。",
};

/** `next` 参数只接受站内相对路径，避免开放重定向。 */
function safeNextPath(raw: string | string[] | undefined): string {
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (!value || !value.startsWith("/") || value.startsWith("//")) {
    return "/";
  }
  // 不允许跳到登录/注册页本身
  if (value.startsWith("/login") || value.startsWith("/register")) {
    return "/";
  }
  return value;
}

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const nextPath = safeNextPath(params?.next);

  return (
    <main className="bg-scene-full relative flex min-h-screen items-center justify-center overflow-hidden px-4">
      <div className="absolute inset-0 bg-white/40" aria-hidden="true" />
      <LoginOrnaments />
      <Card className="relative z-10 w-full max-w-sm">
        <h1 className="text-2xl font-semibold text-ink">登录</h1>
        <p className="mt-1 text-sm text-secondary">
          按天学完一门课。公开课打开就能学，也可以用主题再开一门。
        </p>
        <LoginForm nextPath={nextPath} />
      </Card>
    </main>
  );
}
