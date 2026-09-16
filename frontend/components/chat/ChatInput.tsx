"use client";

/**
 * 消息输入区（CHG-032 换皮）：固定在对话面板底部，使用 Input / Button 原语。
 */

import { useState, FormEvent } from "react";

import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";

interface ChatInputProps {
  onSend: (message: string) => void;
  isLoading: boolean;
}

export default function ChatInput({ onSend, isLoading }: ChatInputProps) {
  const [input, setInput] = useState("");

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || isLoading) return;
    onSend(trimmed);
    setInput("");
  };

  return (
    <form onSubmit={handleSubmit} className="flex gap-2 border-t border-line p-4">
      <Input
        type="text"
        value={input}
        onChange={(e) => setInput(e.target.value)}
        placeholder="输入你的问题、题目或学习需求..."
        disabled={isLoading}
        className="flex-1"
      />
      <Button type="submit" disabled={isLoading || !input.trim()}>
        {isLoading ? "思考中..." : "发送"}
      </Button>
    </form>
  );
}
