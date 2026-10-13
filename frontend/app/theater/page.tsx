import type { Metadata } from "next";

import { verifySession } from "@/app/lib/dal";
import TheaterLobby from "@/components/theater/TheaterLobby";

export const metadata: Metadata = { title: "实战剧场 · 学习小助手" };

export default async function TheaterPage() {
  await verifySession();
  return <TheaterLobby />;
}
