"use client";

/**
 * 管理员：用户列表、代开账号、改额度/停用、用量明细（CHG-033）。
 */

import { useCallback, useEffect, useState } from "react";

import Badge from "@/components/ui/Badge";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import ConfirmModal from "@/components/ui/ConfirmModal";
import Input from "@/components/ui/Input";
import PageHeader from "@/components/ui/PageHeader";
import Spinner from "@/components/ui/Spinner";
import { useAuth } from "@/components/layout/AuthContext";
import { formatQuotaTokensLine, formatTokens } from "@/lib/quota";
import {
  createAdminUser,
  listAdminUsers,
  listUserUsage,
  patchAdminUser,
} from "@/services/adminUserService";
import type { AdminUserItem, UsageEventItem } from "@/types/auth";

const USERNAME_PATTERN = /^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$/;
const LABEL_CLASS = "block text-sm font-medium text-secondary";

export default function UserAdminPanel() {
  const { me, loaded: meLoaded } = useAuth();
  const [items, setItems] = useState<AdminUserItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  const [quota, setQuota] = useState("1000000");
  const [creating, setCreating] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editQuota, setEditQuota] = useState("");
  const [editPassword, setEditPassword] = useState("");
  const [savingId, setSavingId] = useState<string | null>(null);

  const [disableTarget, setDisableTarget] = useState<AdminUserItem | null>(null);
  const [usageUser, setUsageUser] = useState<string | null>(null);
  const [usageItems, setUsageItems] = useState<UsageEventItem[] | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await listAdminUsers();
      setItems(res.items);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!me?.is_platform_admin) return;
    let cancelled = false;
    void (async () => {
      try {
        const res = await listAdminUsers();
        if (cancelled) return;
        setItems(res.items);
        setError(null);
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "加载失败");
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [me?.is_platform_admin]);

  if (!meLoaded) {
    return (
      <div className="flex justify-center py-16">
        <Spinner />
      </div>
    );
  }

  if (!me?.is_platform_admin) {
    return (
      <div className="space-y-4">
        <PageHeader title="无权访问" description="需要管理员权限。" />
        <Banner tone="danger">当前账号不是管理员，无法打开用户管理。</Banner>
      </div>
    );
  }

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    setNotice(null);
    setError(null);
    if (!USERNAME_PATTERN.test(username)) {
      setError("用户名只能由字母、数字、下划线、连字符组成（3-32 位，且不能以下划线开头）");
      return;
    }
    if (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) {
      setError("密码至少 8 位，且同时包含字母与数字");
      return;
    }
    const quotaNum = Number(quota);
    if (!Number.isInteger(quotaNum) || quotaNum < 0) {
      setError("月额度须为大于等于 0 的整数");
      return;
    }
    setCreating(true);
    try {
      await createAdminUser({
        username,
        password,
        display_name: displayName,
        monthly_token_quota: quotaNum,
      });
      setUsername("");
      setDisplayName("");
      setPassword("");
      setQuota("1000000");
      setNotice(`已开通账号 ${username}`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "开通失败");
    } finally {
      setCreating(false);
    }
  };

  const handleSave = async (userId: string) => {
    setSavingId(userId);
    setError(null);
    setNotice(null);
    try {
      const body: { monthly_token_quota?: number; password?: string } = {};
      if (editQuota.trim()) {
        const n = Number(editQuota);
        if (!Number.isInteger(n) || n < 0) {
          setError("月额度须为大于等于 0 的整数");
          setSavingId(null);
          return;
        }
        body.monthly_token_quota = n;
      }
      if (editPassword.trim()) body.password = editPassword;
      if (body.monthly_token_quota === undefined && !body.password) {
        setEditingId(null);
        setSavingId(null);
        return;
      }
      await patchAdminUser(userId, body);
      setEditingId(null);
      setEditPassword("");
      setNotice(`已更新 ${userId}`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "更新失败");
    } finally {
      setSavingId(null);
    }
  };

  const handleToggleActive = async () => {
    if (!disableTarget) return;
    setSavingId(disableTarget.id);
    try {
      await patchAdminUser(disableTarget.id, { is_active: !disableTarget.is_active });
      setNotice(
        disableTarget.is_active ? `已停用 ${disableTarget.id}` : `已启用 ${disableTarget.id}`,
      );
      setDisableTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "更新失败");
    } finally {
      setSavingId(null);
    }
  };

  const handleLoadUsage = async (userId: string) => {
    if (usageUser === userId) {
      setUsageUser(null);
      setUsageItems(null);
      return;
    }
    setUsageUser(userId);
    setUsageItems(null);
    try {
      const res = await listUserUsage(userId);
      setUsageItems(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载用量失败");
      setUsageUser(null);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="用户管理"
        description="开通账号、调整每月 token 额度、停用账号。提权请用命令行 scripts.set_admin。"
        actions={
          <Button variant="secondary" size="sm" onClick={load} loading={loading}>
            刷新
          </Button>
        }
      />

      {error && (
        <Banner tone="danger" onDismiss={() => setError(null)}>
          {error}
        </Banner>
      )}
      {notice && (
        <Banner tone="success" onDismiss={() => setNotice(null)}>
          {notice}
        </Banner>
      )}

      <Card title="开通账号">
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={handleCreate}>
          <label className="block">
            <span className={LABEL_CLASS}>用户名</span>
            <Input className="mt-1" value={username} onChange={(e) => setUsername(e.target.value)} required />
          </label>
          <label className="block">
            <span className={LABEL_CLASS}>展示名（可选）</span>
            <Input className="mt-1" value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
          </label>
          <label className="block">
            <span className={LABEL_CLASS}>初始密码</span>
            <Input
              className="mt-1"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </label>
          <label className="block">
            <span className={LABEL_CLASS}>月额度（token）</span>
            <Input className="mt-1" value={quota} onChange={(e) => setQuota(e.target.value)} />
          </label>
          <div className="sm:col-span-2">
            <Button type="submit" loading={creating}>
              开通
            </Button>
          </div>
        </form>
      </Card>

      <Card title="账号列表" bodyClassName="overflow-x-auto">
        {loading && items.length === 0 ? (
          <div className="flex justify-center py-8">
            <Spinner />
          </div>
        ) : (
          <table className="w-full min-w-[40rem] text-left text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th className="py-2 pr-3 font-medium">用户</th>
                <th className="py-2 pr-3 font-medium">状态</th>
                <th className="py-2 pr-3 font-medium">本月额度</th>
                <th className="py-2 font-medium">操作</th>
              </tr>
            </thead>
            <tbody>
              {items.map((u) => (
                <tr key={u.id} className="border-b border-line last:border-0">
                  <td className="py-3 pr-3 align-top">
                    <div className="font-medium text-ink">{u.id}</div>
                    {u.display_name && u.display_name !== u.id && (
                      <div className="text-xs text-muted">{u.display_name}</div>
                    )}
                  </td>
                  <td className="py-3 pr-3 align-top">
                    <div className="flex flex-wrap gap-1">
                      {u.is_platform_admin && <Badge tone="blue">管理员</Badge>}
                      <Badge tone={u.is_active ? "green" : "red"}>{u.is_active ? "启用" : "停用"}</Badge>
                    </div>
                  </td>
                  <td className="py-3 pr-3 align-top text-secondary">
                    {formatQuotaTokensLine(u)}
                    {u.usage_month ? (
                      <div className="text-xs text-muted">{u.usage_month}</div>
                    ) : null}
                  </td>
                  <td className="py-3 align-top">
                    <div className="flex flex-wrap gap-2">
                      {!u.is_platform_admin && (
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => {
                            setEditingId(u.id);
                            setEditQuota(String(u.monthly_token_quota ?? 1000000));
                            setEditPassword("");
                          }}
                        >
                          改额度
                        </Button>
                      )}
                      <Button variant="ghost" size="sm" onClick={() => handleLoadUsage(u.id)}>
                        {usageUser === u.id ? "收起用量" : "用量"}
                      </Button>
                      {u.id !== me.id && (
                        <Button
                          variant={u.is_active ? "danger-ghost" : "secondary"}
                          size="sm"
                          onClick={() => setDisableTarget(u)}
                        >
                          {u.is_active ? "停用" : "启用"}
                        </Button>
                      )}
                    </div>
                    {editingId === u.id && (
                      <div className="mt-3 space-y-2 rounded-md border border-line bg-subtle p-3">
                        <label className="block">
                          <span className={LABEL_CLASS}>月额度</span>
                          <Input
                            className="mt-1"
                            value={editQuota}
                            onChange={(e) => setEditQuota(e.target.value)}
                          />
                        </label>
                        <label className="block">
                          <span className={LABEL_CLASS}>重置密码（留空则不改）</span>
                          <Input
                            className="mt-1"
                            type="password"
                            value={editPassword}
                            onChange={(e) => setEditPassword(e.target.value)}
                          />
                        </label>
                        <div className="flex gap-2">
                          <Button size="sm" onClick={() => handleSave(u.id)} loading={savingId === u.id}>
                            保存
                          </Button>
                          <Button variant="ghost" size="sm" onClick={() => setEditingId(null)}>
                            取消
                          </Button>
                        </div>
                      </div>
                    )}
                    {usageUser === u.id && (
                      <div className="mt-3 text-xs text-secondary">
                        {usageItems == null ? (
                          <Spinner />
                        ) : usageItems.length === 0 ? (
                          "暂无用量记录"
                        ) : (
                          <ul className="space-y-1">
                            {usageItems.map((ev) => (
                              <li key={ev.id}>
                                {ev.created_at ?? ""} · {ev.purpose} · {formatTokens(ev.total_tokens)} token
                                {ev.model ? ` · ${ev.model}` : ""}
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      <ConfirmModal
        open={Boolean(disableTarget)}
        title={disableTarget?.is_active ? "停用账号" : "启用账号"}
        confirmText={disableTarget?.is_active ? "停用" : "启用"}
        confirmVariant={disableTarget?.is_active ? "danger" : "primary"}
        loading={savingId === disableTarget?.id}
        onConfirm={() => void handleToggleActive()}
        onCancel={() => setDisableTarget(null)}
      >
        {disableTarget
          ? disableTarget.is_active
            ? `停用后 ${disableTarget.id} 将无法登录。`
            : `启用后 ${disableTarget.id} 可重新登录。`
          : null}
      </ConfirmModal>
    </div>
  );
}
