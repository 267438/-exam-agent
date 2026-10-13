import { redirect } from "next/navigation";

/** 旧入口只做只读跳转。聊天 API 仍保留，课程内单轮教练不经过这里。 */
export default function ChatPage() {
  redirect("/theater");
}
