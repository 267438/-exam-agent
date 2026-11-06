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
import PasswordInput from "@/components/ui/PasswordInput";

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
    <main className="bg-scene-full relative flex min-h-screen min-h-dvh items-center justify-center overflow-x-hidden px-4 py-8 sm:px-6 sm:py-12">
      <div className="absolute inset-0 bg-white/45" aria-hidden="true" />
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
          <p className="text-xs font-medium tracking-widest text-primary">开始一段学习</p>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight text-ink">创建你的账号</h1>
          <p className="mt-2 text-sm leading-relaxed text-secondary">公开课打开就能学，也可以用一个主题再开一门。</p>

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
              aria-invalid={Boolean(error) && !USERNAME_PATTERN.test(username)}
              aria-describedby={error ? "register-error" : undefined}
              required
              className="mt-1.5"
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
              autoComplete="nickname"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              disabled={submitting}
              className="mt-1.5"
              placeholder="例如：准备省考的小李"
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
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={submitting}
                aria-invalid={Boolean(error) && (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password))}
                aria-describedby={error ? "register-error" : undefined}
                required
                placeholder="至少 8 位，含字母与数字"
              />
            </div>
          </div>

          <div>
            <label htmlFor="confirm" className={LABEL_CLASS}>
              确认密码
            </label>
            <div className="mt-1.5">
              <PasswordInput
                id="confirm"
                name="confirm"
                autoComplete="new-password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                disabled={submitting}
                aria-invalid={Boolean(error) && password !== confirm}
                aria-describedby={error ? "register-error" : undefined}
                required
                placeholder="再次输入密码"
              />
            </div>
          </div>

          <FieldError id="register-error">{error}</FieldError>

          <Button type="submit" className="w-full" loading={submitting}>
            {submitting ? "注册中…" : "注册并登录"}
          </Button>
        </form>

        <p className="mt-4 text-center text-sm text-secondary">
          已有账号？
          <Link href="/login" className="ml-1 inline-flex min-h-11 items-center font-medium text-primary underline underline-offset-4">
            去登录
          </Link>
        </p>
        </Card>
        <p className="mt-5 text-center text-xs tracking-wide text-secondary">学习进度与私有课程仅对当前账号可见</p>
      </div>
    </main>
  );
}
