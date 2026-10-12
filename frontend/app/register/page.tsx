/**
 * 注册页 —— CHG-010
 *
 * 客户端组件：POST 同源 `/api/auth/register`。
 * 用户名规则与后端一致（字母/数字/下划线/连字符，3-32 位，不能以下划线开头），
 * 这里做前端预校验以给出即时反馈，最终仍由后端校验。
 *
 * 视觉（CHG-032）：居中卡片 + 表单原语；本页不进 AppShell。
 */

"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import FieldError from "@/components/ui/FieldError";
import Input from "@/components/ui/Input";

const USERNAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$/;

/** 字段标签的统一外观 */
const LABEL_CLASS = "block text-sm font-medium text-secondary";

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
      router.replace("/");
    } catch {
      setError("网络错误，请检查后端服务是否已启动");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="bg-scene-full relative flex min-h-screen items-center justify-center px-4">
      <div className="absolute inset-0 bg-white/40" aria-hidden="true" />
      <Card className="relative z-10 w-full max-w-sm">
        <h1 className="text-2xl font-semibold text-ink">注册</h1>
        <p className="mt-1 text-sm text-secondary">
          按天学完一门课。公开课打开就能学，也可以用主题再开一门。
        </p>

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <div>
            <label htmlFor="username" className={LABEL_CLASS}>
              用户名
            </label>
            <Input
              id="username"
              name="username"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              required
              className="mt-1"
              placeholder="字母/数字/下划线/连字符"
            />
          </div>

          <div>
            <label htmlFor="displayName" className={LABEL_CLASS}>
              展示名（可选）
            </label>
            <Input
              id="displayName"
              name="displayName"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className="mt-1"
              placeholder="例如：准备省考的小李"
            />
          </div>

          <div>
            <label htmlFor="password" className={LABEL_CLASS}>
              密码
            </label>
            <Input
              id="password"
              name="password"
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
              className="mt-1"
              placeholder="至少 8 位，含字母与数字"
            />
          </div>

          <div>
            <label htmlFor="confirm" className={LABEL_CLASS}>
              确认密码
            </label>
            <Input
              id="confirm"
              name="confirm"
              type="password"
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              required
              className="mt-1"
            />
          </div>

          <FieldError>{error}</FieldError>

          <Button type="submit" className="w-full" loading={submitting}>
            {submitting ? "注册中…" : "注册并登录"}
          </Button>
        </form>

        <p className="mt-6 text-center text-sm text-secondary">
          已有账号？
          <Link href="/login" className="ml-1 font-medium text-primary underline">
            去登录
          </Link>
        </p>
      </Card>
    </main>
  );
}
