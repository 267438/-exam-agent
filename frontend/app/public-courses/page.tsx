import type { Metadata } from "next";

import PublicCourseCatalog from "./PublicCourseCatalog";
import { verifySession } from "@/app/lib/dal";

export const metadata: Metadata = {
  title: "公开课 · 学习小助手",
  description: "既定公开课：按天学习、满分过关、间隔复习",
};

export default async function PublicCoursesPage() {
  await verifySession();
  return <PublicCourseCatalog />;
}
