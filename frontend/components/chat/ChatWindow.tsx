"use client";

import { useState, useRef, useEffect, useCallback } from "react";
import Link from "next/link";
import { ChatMessage, ModuleType, StageType } from "@/types/chat";
import { sendChatMessageStream } from "@/services/chatService";
import MessageList from "./MessageList";
import ChatInput from "./ChatInput";
import HomeLink from "@/components/HomeLink";
import LogoutButton from "@/components/LogoutButton";

const MODULES: ModuleType[] = [
  "通用",
  "行测",
  "申论",
  "错题复盘",
  "学习计划",
  "大模型学习",
];
const STAGES: StageType[] = ["基础学习", "强化刷题", "冲刺模考", "申论专项"];

export default function ChatWindow() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [module, setModule] = useState<ModuleType>("通用");
  const [stage, setStage] = useState<StageType>("基础学习");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [streamingText, setStreamingText] = useState("");
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isLoading, streamingText]);

  const handleSend = useCallback(async (message: string) => {
    setError(null);
    setStreamingText("");

    const userMsg: ChatMessage = { role: "user", content: message };
    setMessages((prev) => [...prev, userMsg]);
    setIsLoading(true);

    try {
      await sendChatMessageStream(
        { module, stage, message, history: messages },
        // onChunk: 每收到一个文本片段，更新流式文本
        (text) => {
          setStreamingText((prev) => prev + text);
        },
        // onDone: 流结束后，将完整文本作为一条助手消息加入历史
        (fullText) => {
          const assistantMsg: ChatMessage = { role: "assistant", content: fullText };
          setMessages((prev) => [...prev, assistantMsg]);
          setStreamingText("");
          setIsLoading(false);
        },
      );
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : "请求失败";
      setError(errMsg);
      setStreamingText("");
      setIsLoading(false);
    }
  }, [module, stage, messages]);

  const handleClear = () => {
    setMessages([]);
    setError(null);
    setStreamingText("");
  };

  return (
    <div className="flex h-screen bg-gray-50">
      {/* 侧边栏 */}
      <aside className="w-64 bg-white border-r border-gray-200 flex flex-col p-4 gap-4">
        <h1 className="text-xl font-bold text-gray-800">📚 考公 Agent</h1>
        <hr className="border-gray-200" />

        <nav className="flex flex-col gap-2">
          <HomeLink className="block px-4 py-2 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors" />
          <span className="px-4 py-2 text-sm text-blue-600 bg-blue-50 rounded-lg font-medium">
            💬 智能对话
          </span>
          <Link
            href="/review"
            className="px-4 py-2 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
          >
            📝 错题本
          </Link>
          <Link
            href="/ai-learning"
            className="px-4 py-2 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
          >
            🧠 大模型学习
          </Link>
          <Link
            href="/courses"
            className="px-4 py-2 text-sm text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
          >
            🎓 自定义课程
          </Link>
        </nav>

        <div>
          <label className="block text-sm font-medium text-gray-600 mb-1">备考阶段</label>
          <select
            value={stage}
            onChange={(e) => setStage(e.target.value as StageType)}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          >
            {STAGES.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-sm font-medium text-gray-600 mb-1">对话模块</label>
          <select
            value={module}
            onChange={(e) => setModule(e.target.value as ModuleType)}
            className="w-full px-3 py-2 border border-gray-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          >
            {MODULES.map((m) => (
              <option key={m} value={m}>{m}</option>
            ))}
          </select>
        </div>

        <hr className="border-gray-200" />

        <button
          onClick={handleClear}
          className="px-4 py-2 text-sm text-red-600 border border-red-200 rounded-lg hover:bg-red-50 transition-colors"
        >
          🗑️ 清空对话
        </button>

        <div className="mt-auto text-xs text-gray-400 space-y-2">
          <p>胡小冬的专属考公助手</p>
          <p>当前：{stage} · {module}</p>
          <LogoutButton className="text-xs text-gray-500 hover:text-red-600 transition-colors" />
        </div>
      </aside>

      {/* 聊天主区域 */}
      <main className="flex-1 flex flex-col">
        <MessageList
          messages={messages}
          isLoading={isLoading}
          streamingText={streamingText}
        />

        {error && (
          <div className="mx-4 mb-2 px-4 py-2 bg-red-50 border border-red-200 rounded-lg text-red-600 text-sm">
            ❌ {error}
          </div>
        )}

        <ChatInput onSend={handleSend} isLoading={isLoading} />
        <div ref={bottomRef} />
      </main>
    </div>
  );
}
