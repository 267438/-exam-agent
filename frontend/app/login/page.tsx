/**
 * 登录页（Server Component 外壳）—— CHG-010
 *
 * 由服务端解析 `?next=` 并传给客户端表单：
 * 客户端表单因此无需 `useSearchParams()`，避免 Next.js 16 在静态预渲染时
 * 报 missing-suspense-with-csr-bailout。
 */

import type { Metadata } from "next";

import LoginForm from "@/components/LoginForm";

export const metadata: Metadata = {
  title: "登录 · 个人考公 Agent",
  description: "登录后使用备考智能体与个人学习资料",
};

/** `next` 参数只接受站内相对路径，避免开放重定向。 */
function safeNextPath(raw: string | string[] | undefined): string {
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (!value || !value.startsWith("/") || value.startsWith("//")) {
    return "/ai-learning";
  }
  // 不允许跳到登录/注册页本身
  if (value.startsWith("/login") || value.startsWith("/register")) {
    return "/ai-learning";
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
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">登录</h1>
        <p className="mt-1 text-sm text-slate-500">个人考公备考智能体</p>
        <LoginForm nextPath={nextPath} />
      </div>
    </main>
  );
}
