"use client";

import { useState } from "react";

import MarkdownView from "@/components/ai-learning/MarkdownView";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Textarea from "@/components/ui/Textarea";
import type { RecallOutcome, ReviewItem } from "@/types/aiLearning";

interface ReviewDueListProps {
  items: ReviewItem[];
  onComplete: (chunkId: number, outcome: RecallOutcome, recall: string) => void;
  completingId: number | null;
}

function RecallCard({ item, onComplete, busy }: {
  item: ReviewItem;
  onComplete: ReviewDueListProps["onComplete"];
  busy: boolean;
}) {
  const [recall, setRecall] = useState("");
  const [revealed, setRevealed] = useState(false);
  return (
    <li className={`space-y-3 rounded-md border p-3 ${item.is_weak ? "border-warning-border bg-warning-subtle" : "border-line bg-subtle"}`}>
      <div className="flex flex-wrap items-center gap-2 text-xs text-secondary">
        <Badge tone="neutral">Day {item.day}</Badge>
        {item.is_weak && <Badge tone="amber">需要巩固</Badge>}
        <span>逾期 {item.overdue_days} 天 · 间隔 {item.interval_days} 天 · 已回忆 {item.review_count} 次</span>
      </div>
      <p className="text-sm font-medium text-ink">{item.title}</p>
      <label className="block space-y-2 text-sm text-secondary">
        <span>{item.cue || "先不看讲义，用自己的话解释这个知识点，并举一个例子。"}</span>
        <Textarea value={recall} maxLength={4000} rows={3} disabled={busy || revealed} onChange={(e) => setRecall(e.target.value)} placeholder="写出你还记得的内容；忘记了也可以如实写下。" />
      </label>
      {!revealed ? (
        <Button variant="secondary" size="sm" disabled={!recall.trim()} onClick={() => setRevealed(true)}>揭晓讲义，核对回忆</Button>
      ) : (
        <>
          <div className="rounded-md border border-line bg-surface p-3"><MarkdownView content={item.reference || "请回到对应讲义核对。"} /></div>
          <p className="text-xs text-secondary">对照后如实自评：只有记得才延长间隔；模糊会缩短，忘记则明天再来。</p>
          <div className="flex flex-wrap gap-2">
            {([ ["remembered", "记得"], ["partial", "模糊"], ["forgot", "忘记"] ] as const).map(([outcome, label]) => (
              <Button key={outcome} size="sm" variant="secondary" loading={busy} onClick={() => onComplete(item.chunk_id, outcome, recall)}>{label}</Button>
            ))}
          </div>
        </>
      )}
    </li>
  );
}

export default function ReviewDueList({ items, onComplete, completingId }: ReviewDueListProps) {
  return (
    <Card title="到期回忆" actions={<span className="text-sm text-secondary">{items.length} 项</span>}>
      {items.length === 0 ? <p className="py-4 text-center text-sm text-muted">暂无到期复习项</p> : (
        <ul className="space-y-3">
          {items.map((item) => <RecallCard key={`${item.chunk_id}:${item.due_date}`} item={item} onComplete={onComplete} busy={completingId === item.chunk_id} />)}
        </ul>
      )}
    </Card>
  );
}
