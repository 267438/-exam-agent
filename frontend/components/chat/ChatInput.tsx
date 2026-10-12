"use client";

/**
 * 消息输入区：多行自动增高，Enter 发送、Shift+Enter 换行。
 */

import { useEffect, useRef, useState, FormEvent, KeyboardEvent } from "react";

import Button from "@/components/ui/Button";
import Textarea from "@/components/ui/Textarea";

/** 自动增高上限：约 6 行（行高 1.5rem × 6 + padding） */
const MAX_HEIGHT_PX = 144;

interface ChatInputProps {
  onSend: (message: string) => void;
  isLoading: boolean;
}

export default function ChatInput({ onSend, isLoading }: ChatInputProps) {
  const [input, setInput] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const resize = () => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, MAX_HEIGHT_PX)}px`;
  };

  useEffect(() => {
    resize();
  }, [input]);

  const submit = () => {
    const trimmed = input.trim();
    if (!trimmed || isLoading) return;
    onSend(trimmed);
    setInput("");
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    submit();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== "Enter" || e.shiftKey) return;
    // 中文输入法选词时 Enter 不应发送（部分浏览器用 keyCode 229）
    if (e.nativeEvent.isComposing || e.keyCode === 229) return;
    e.preventDefault();
    submit();
  };

  return (
    <form onSubmit={handleSubmit} className="border-t border-line p-4">
      <div className="flex items-end gap-2">
        <Textarea
          ref={textareaRef}
          compact
          rows={1}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="输入问题、粘贴题目或学习需求…"
          disabled={isLoading}
          className="max-h-36 flex-1 overflow-y-auto leading-6"
          aria-label="对话输入"
        />
        <Button type="submit" disabled={!input.trim()} loading={isLoading}>
          {isLoading ? "思考中" : "发送"}
        </Button>
      </div>
      <p className="mt-1.5 text-xs text-muted">Enter 发送 · Shift+Enter 换行</p>
    </form>
  );
}
