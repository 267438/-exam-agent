import ChatWindow from "@/components/chat/ChatWindow";
import { verifySession } from "@/app/lib/dal";

export default async function ChatPage() {
  await verifySession();
  return <ChatWindow />;
}
