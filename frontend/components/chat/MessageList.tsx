"use client";

import { ChatMessage } from "@/types/chat";

interface MessageListProps {
  messages: ChatMessage[];
  isLoading: boolean;
  streamingText: string;
}

export default function MessageList({ messages, isLoading, streamingText }: MessageListProps) {
  if (messages.length === 0 && !streamingText) {
    return (
      <div className="flex-1 flex items-center justify-center text-gray-400 p-8">
        <div className="text-center">
          <p className="text-4xl mb-4">📚</p>
          <p className="text-lg font-medium">你好胡小冬！我是你的专属考公助手。</p>
          <p className="mt-2 text-sm">你可以向我提问行测题目、申论材料、错题复盘，或者让我帮你制定学习计划。</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 overflow-y-auto p-4 space-y-4">
      {messages.map((msg, index) => (
        <div
          key={index}
          className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
        >
          <div
            className={`max-w-[80%] px-4 py-3 rounded-2xl whitespace-pre-wrap leading-relaxed ${
              msg.role === "user"
                ? "bg-blue-600 text-white rounded-br-md"
                : "bg-gray-100 text-gray-800 rounded-bl-md"
            }`}
          >
            {msg.content}
          </div>
        </div>
      ))}

      {/* 流式输出中的助手消息 */}
      {streamingText && (
        <div className="flex justify-start">
          <div className="max-w-[80%] px-4 py-3 rounded-2xl rounded-bl-md bg-gray-100 text-gray-800 whitespace-pre-wrap leading-relaxed">
            {streamingText}
            <span className="inline-block w-1.5 h-4 ml-0.5 bg-blue-500 animate-pulse align-middle" />
          </div>
        </div>
      )}

      {/* 等待响应时的加载提示 */}
      {isLoading && !streamingText && (
        <div className="flex justify-start">
          <div className="bg-gray-100 text-gray-800 px-4 py-3 rounded-2xl rounded-bl-md">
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
