/**
 * 登录表单（客户端组件）—— CHG-010
 *
 * 从页面组件接收已解析好的 `nextPath`，自身**不使用 `useSearchParams()`**：
 * 该 hook 在静态预渲染时需要 Suspense 边界，否则 `next build` 会直接失败
 * （Next.js 16 的 missing-suspense-with-csr-bailout）。
 * 由 Server Component 解析 searchParams 更直接，也避免整页退化为客户端渲染。
 */

"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

export default function LoginForm({ nextPath }: { nextPath: string }) {
  const router = useRouter();

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [registrationOpen, setRegistrationOpen] = useState(true);

  // 后端可关闭自助注册，这里据此决定是否展示注册入口
  useEffect(() => {
    let cancelled = false;
    fetch("/api/auth/config")
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!cancelled && data) setRegistrationOpen(Boolean(data.registration_open));
      })
      .catch(() => {
        /* 后端未就绪时保持默认展示，不阻塞登录 */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.detail || `登录失败（HTTP ${res.status}）`);
        return;
      }
      // 用 replace 避免用户回退又回到登录页
      router.replace(nextPath);
    } catch {
      setError("网络错误，请检查后端服务是否已启动");
    } finally {
      setSubmitting(false);
    }
  }

  const inputClass =
    "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none " +
    "focus:border-slate-500 focus:ring-1 focus:ring-slate-500";

  return (
    <>
      <form onSubmit={handleSubmit} className="mt-6 space-y-4">
        <div>
          <label htmlFor="username" className="block text-sm font-medium text-slate-700">
            用户名
          </label>
          <input
            id="username"
            name="username"
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
            className={inputClass}
            placeholder="请输入用户名"
          />
        </div>

        <div>
          <label htmlFor="password" className="block text-sm font-medium text-slate-700">
            密码
          </label>
          <input
            id="password"
            name="password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            className={inputClass}
            placeholder="请输入密码"
          />
        </div>

        {error && (
          <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={submitting}
          className="w-full rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white
                     transition hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {submitting ? "登录中…" : "登录"}
        </button>
      </form>

      {registrationOpen && (
        <p className="mt-6 text-center text-sm text-slate-500">
          还没有账号？
          <Link href="/register" className="ml-1 font-medium text-slate-900 underline">
            注册
          </Link>
        </p>
      )}
    </>
  );
}
