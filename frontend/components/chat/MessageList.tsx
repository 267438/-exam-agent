"use client";

/**
 * 消息列表（CHG-032 换皮）：气泡改用设计 token；
 * 空态问候语去掉硬编码的用户名（系统已支持多用户，见 CHG-010）。
 */

import { ChatMessage } from "@/types/chat";

interface MessageListProps {
  messages: ChatMessage[];
  isLoading: boolean;
  streamingText: string;
}

export default function MessageList({ messages, isLoading, streamingText }: MessageListProps) {
  if (messages.length === 0 && !streamingText) {
    return (
      <div className="flex flex-1 items-center justify-center p-8 text-muted">
        <div className="text-center">
          <p className="mb-4 text-4xl">📚</p>
          <p className="text-lg font-medium text-ink">你好！我是你的专属考公助手。</p>
          <p className="mt-2 text-sm">
            你可以向我提问行测题目、申论材料、错题复盘，或者让我帮你制定学习计划。
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
      {messages.map((msg, index) => (
        <div
          key={index}
          className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
        >
          <div
            className={`max-w-[80%] rounded-lg px-4 py-3 text-[15px] leading-7 whitespace-pre-wrap ${
              msg.role === "user"
                ? "rounded-br-md bg-primary text-white"
                : "rounded-bl-md bg-subtle text-ink"
            }`}
          >
            {msg.content}
          </div>
        </div>
      ))}

      {/* 流式输出中的助手消息 */}
      {streamingText && (
        <div className="flex justify-start">
          <div className="max-w-[80%] rounded-lg rounded-bl-md bg-subtle px-4 py-3 text-[15px] leading-7 whitespace-pre-wrap text-ink">
            {streamingText}
            <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse bg-primary align-middle" />
          </div>
        </div>
      )}

      {/* 等待响应时的加载提示 */}
      {isLoading && !streamingText && (
        <div className="flex justify-start">
          <div className="rounded-lg rounded-bl-md bg-subtle px-4 py-3 text-ink">
            <span className="inline-flex gap-1">
              <span className="animate-bounce" style={{ animationDelay: "0ms" }}>.</span>
              <span className="animate-bounce" style={{ animationDelay: "150ms" }}>.</span>
              <span className="animate-bounce" style={{ animationDelay: "300ms" }}>.</span>
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
