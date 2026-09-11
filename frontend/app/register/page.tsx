/**
 * 注册页 —— CHG-010
 *
 * 客户端组件：POST 同源 `/api/auth/register`。
 * 用户名规则与后端一致（字母/数字/下划线/连字符，3-32 位，不能以下划线开头），
 * 这里做前端预校验以给出即时反馈，最终仍由后端校验。
 */

"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

const USERNAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$/;

export default function RegisterPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  function validate(): string {
    if (!USERNAME_PATTERN.test(username)) {
      return "用户名只能由字母、数字、下划线、连字符组成（3-32 位，不能以下划线开头）";
    }
    if (password.length < 8) return "密码长度至少 8 位";
    if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) return "密码需同时包含字母与数字";
    if (password !== confirm) return "两次输入的密码不一致";
    return "";
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const localError = validate();
    if (localError) {
      setError(localError);
      return;
    }

    setError("");
    setSubmitting(true);
    try {
      const res = await fetch("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password, display_name: displayName }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(data.detail || `注册失败（HTTP ${res.status}）`);
        return;
      }
      router.replace("/ai-learning");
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
    <main className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">注册</h1>
        <p className="mt-1 text-sm text-slate-500">
          每个账号拥有独立的学习进度与资料，互相不可见
        </p>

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
              placeholder="字母/数字/下划线/连字符"
            />
          </div>

          <div>
            <label htmlFor="displayName" className="block text-sm font-medium text-slate-700">
              展示名（可选）
            </label>
            <input
              id="displayName"
              name="displayName"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className={inputClass}
              placeholder="例如：胡小冬"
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
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              className={inputClass}
              placeholder="至少 8 位，含字母与数字"
            />
          </div>

          <div>
            <label htmlFor="confirm" className="block text-sm font-medium text-slate-700">
              确认密码
            </label>
            <input
              id="confirm"
              name="confirm"
              type="password"
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              required
              className={inputClass}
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
            {submitting ? "注册中…" : "注册并登录"}
          </button>
        </form>

        <p className="mt-6 text-center text-sm text-slate-500">
          已有账号？
          <Link href="/login" className="ml-1 font-medium text-slate-900 underline">
            去登录
          </Link>
        </p>
      </div>
    </main>
  );
}
