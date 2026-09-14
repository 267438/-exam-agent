"use client";

/**
 * 登出按钮：各页侧栏共用，避免只有学习看板能退出。
 */

import { useState } from "react";

export default function LogoutButton({
  className = "text-[11px] text-gray-500 hover:text-red-600 transition-colors disabled:opacity-50",
}: {
  className?: string;
}) {
  const [loggingOut, setLoggingOut] = useState(false);

  const handleLogout = async () => {
    setLoggingOut(true);
    try {
      await fetch("/api/auth/logout", { method: "POST" });
      window.location.href = "/login";
    } catch {
      setLoggingOut(false);
    }
  };

  return (
    <button
      type="button"
      onClick={handleLogout}
      disabled={loggingOut}
      className={className}
    >
      {loggingOut ? "登出中…" : "登出"}
    </button>
  );
}
