"use client";

/**
 * 智能对话窗口（CHG-032 换皮）。
 *
 * 骨架变化：原先自带左侧栏（全局导航 + 阶段/模块选择 + 清空）。
 * 全局导航已由 AppShell 顶栏承担，阶段/模块/清空上移到 PageHeader 的 actions，
 * 本页因此从整屏两栏变为 standard 模式的居中内容页。
 *
 * 对话面板固定 70vh 高：消息区独立滚动、输入框常驻面板底部，
 * 这样既符合 standard 模式的居中容器，又不会让长对话把输入框推走。
 */

import { useState, useRef, useEffect, useCallback } from "react";
import { ChatMessage, ModuleType, StageType } from "@/types/chat";
import { sendChatMessageStream } from "@/services/chatService";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import PageHeader from "@/components/ui/PageHeader";
import MessageList from "./MessageList";
import ChatInput from "./ChatInput";

const MODULES: ModuleType[] = [
  "通用",
  "行测",
  "申论",
  "错题复盘",
  "学习计划",
  "大模型学习",
];
const STAGES: StageType[] = ["基础学习", "强化刷题", "冲刺模考", "申论专项"];

/** 原生 select 的统一外观（本期不做 Select 原语） */
const SELECT_CLASS =
  "rounded-md border border-line-strong bg-surface px-3 py-1.5 text-sm text-ink " +
  "outline-none transition focus:border-primary focus:ring-2 focus:ring-primary/20";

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
    <div className="space-y-5">
      <PageHeader
        title="智能对话"
        description={`当前策略：${stage} · ${module}`}
        actions={
          <>
            <select
              value={stage}
              onChange={(e) => setStage(e.target.value as StageType)}
              className={SELECT_CLASS}
              aria-label="备考阶段"
            >
              {STAGES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <select
              value={module}
              onChange={(e) => setModule(e.target.value as ModuleType)}
              className={SELECT_CLASS}
              aria-label="对话模块"
            >
              {MODULES.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
            <Button variant="secondary" size="sm" onClick={handleClear}>
              清空对话
            </Button>
          </>
        }
      />

      {error && (
        <Banner tone="danger" onDismiss={() => setError(null)}>
          {error}
        </Banner>
      )}

      {/* 对话面板：消息区内部滚动，输入框常驻面板底部 */}
      <div className="flex h-[70vh] min-h-0 flex-col overflow-hidden rounded-lg border border-line bg-surface">
        <MessageList
          messages={messages}
          isLoading={isLoading}
          streamingText={streamingText}
        />
        <ChatInput onSend={handleSend} isLoading={isLoading} />
      </div>
      <div ref={bottomRef} />
    </div>
  );
}
