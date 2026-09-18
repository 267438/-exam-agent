"use client";

/**
 * 当前登录用户（含额度快照）的一次性拉取。
 *
 * 顶栏、首页、管理员页原先各自 `fetch("/api/auth/me")`，造成重复请求
 * 且用户名/额度闪烁时机不一致。提升到 AppShell，下游用 `useAuth()`。
 */

import { createContext, useContext, useEffect, useState } from "react";

import type { MeUser } from "@/types/auth";

type AuthContextValue = {
  me: MeUser | null;
  /** 首次请求是否结束（成功或失败）。管理员页用它区分「还在加载」和「不是管理员」。 */
  loaded: boolean;
};

const AuthContext = createContext<AuthContextValue>({ me: null, loaded: false });

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<MeUser | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/auth/me")
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (cancelled) return;
        setMe(data?.id ? (data as MeUser) : null);
        setLoaded(true);
      })
      .catch(() => {
        if (!cancelled) setLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return <AuthContext.Provider value={{ me, loaded }}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  return useContext(AuthContext);
}
