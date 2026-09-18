import type { Metadata } from "next";

import UserAdminPanel from "./UserAdminPanel";
import { verifySession } from "@/app/lib/dal";

export const metadata: Metadata = {
  title: "用户管理 · 学习小助手",
  description: "开通账号、调整月额度、查看用量",
};

export default async function AdminUsersPage() {
  await verifySession();
  return <UserAdminPanel />;
}
