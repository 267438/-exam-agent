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
  description: "欢迎来到你的学习助手",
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
    <main className="bg-scene-full relative flex min-h-screen min-h-dvh items-center justify-center overflow-x-hidden px-4 py-8 sm:px-6 sm:py-12">
      <div className="absolute inset-0 bg-white/45" aria-hidden="true" />
      <LoginOrnaments />
      <div className="relative z-10 w-full max-w-[26rem]">
        <div className="flex items-center justify-center gap-3" aria-label="学习小助手">
          <span aria-hidden="true" className="auth-brand-mark font-kai grid h-11 w-11 place-items-center rounded-lg bg-primary text-2xl text-white">
            学
          </span>
          <div>
            <p className="font-kai text-xl font-semibold tracking-wide text-ink">学习小助手</p>
            <p className="mt-0.5 text-xs text-secondary">把一门课，学成每天的进步</p>
          </div>
        </div>
        <Card className="auth-card mt-6">
          <p className="text-xs font-medium tracking-widest text-primary">欢迎回来</p>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight text-ink">继续你的学习</h1>
          <p className="mt-2 text-sm leading-relaxed text-secondary">登录后，从上次停下的地方接着学。</p>
          <LoginForm nextPath={nextPath} />
        </Card>
        <p className="mt-5 text-center text-xs tracking-wide text-secondary">公开课 · 自建课 · 错题复习</p>
      </div>
    </main>
  );
}
