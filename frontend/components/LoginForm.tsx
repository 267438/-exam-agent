/**
 * 登录表单（客户端组件）—— CHG-010
 *
 * 从页面组件接收已解析好的 `nextPath`，自身**不使用 `useSearchParams()`**：
 * 该 hook 在静态预渲染时需要 Suspense 边界，否则 `next build` 会直接失败
 * （Next.js 16 的 missing-suspense-with-csr-bailout）。
 * 由 Server Component 解析 searchParams 更直接，也避免整页退化为客户端渲染。
 *
 * 视觉（CHG-032）：表单控件全部换用 `components/ui` 原语。
 */

"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import Button from "@/components/ui/Button";
import FieldError from "@/components/ui/FieldError";
import Input from "@/components/ui/Input";
import PasswordInput from "@/components/ui/PasswordInput";

/** 字段标签的统一外观 */
const LABEL_CLASS = "block text-sm font-medium text-secondary";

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

  return (
    <>
      <form onSubmit={handleSubmit} className="mt-6 space-y-5">
        <div>
          <label htmlFor="username" className={LABEL_CLASS}>
            用户名
          </label>
          <Input
            id="username"
            name="username"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            disabled={submitting}
            aria-invalid={Boolean(error)}
            aria-describedby={error ? "login-error" : undefined}
            required
            className="mt-1.5"
            placeholder="请输入用户名"
          />
        </div>

        <div>
          <label htmlFor="password" className={LABEL_CLASS}>
            密码
          </label>
          <div className="mt-1.5">
            <PasswordInput
              id="password"
              name="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={submitting}
              aria-invalid={Boolean(error)}
              aria-describedby={error ? "login-error" : undefined}
              required
              placeholder="请输入密码"
            />
          </div>
        </div>

        <FieldError id="login-error">{error}</FieldError>

        <Button type="submit" className="w-full" loading={submitting}>
          {submitting ? "登录中…" : "登录"}
        </Button>
      </form>

      {registrationOpen && (
        <p className="mt-6 text-center text-sm text-secondary">
          还没有账号？
          <Link href="/register" className="ml-1 inline-flex min-h-11 items-center font-medium text-primary underline underline-offset-4">
            注册
          </Link>
        </p>
      )}
    </>
  );
}
