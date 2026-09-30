"use client";

import { useState } from "react";

import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Textarea from "@/components/ui/Textarea";
import { submitPractice } from "@/services/aiLearningService";
import type { PracticeEvidence, ProjectContract } from "@/types/aiLearning";

export default function PracticePanel({ day, courseSlug, contract, evidence }: {
  day: number;
  courseSlug: string;
  contract: ProjectContract;
  evidence?: PracticeEvidence | null;
}) {
  const [command, setCommand] = useState(evidence?.command ?? "");
  const [result, setResult] = useState(evidence?.result ?? "");
  const [checked, setChecked] = useState<number[]>(
    evidence?.contract_version === contract.version ? evidence.checked_items : [],
  );
  const [saved, setSaved] = useState(evidence ?? null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready = command.trim().length > 0 && result.trim().length >= 20 && checked.length === contract.checks.length;

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      setSaved(await submitPractice(day, { command, result, checked_items: checked }, courseSlug));
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mt-4 space-y-3 rounded-lg border border-line p-3">
      <p className="text-sm font-medium text-ink">今日项目增量与实战自评</p>
      <p className="text-xs text-secondary">{contract.project}</p>
      <p className="text-sm text-ink">今日交付：{contract.artifact}</p>
      {contract.transfer_task && <p className="text-sm text-secondary">迁移练习：{contract.transfer_task}</p>}
      {contract.checkpoint && <Banner tone="info">{contract.checkpoint}</Banner>}
      {contract.extensions && contract.extensions.length > 0 && <details className="text-xs text-secondary">
        <summary className="cursor-pointer">选做扩展</summary>
        <ul className="mt-2 list-disc space-y-1 pl-5">{contract.extensions.map((item) => <li key={item}>{item}</li>)}</ul>
      </details>}
      <p className="text-xs text-muted">小测通过、自评提交、延迟回忆分别记录。以下由你核对，系统不会运行你的代码。</p>
      <fieldset className="space-y-2" disabled={saving}>
        <legend className="mb-2 text-xs font-medium text-secondary">运行后确认验收项</legend>
        {contract.checks.map((check, i) => (
          <label key={check} className="flex items-start gap-2 text-sm text-secondary">
            <input type="checkbox" checked={checked.includes(i + 1)} onChange={(e) => {
              setChecked((prev) => e.target.checked ? [...prev, i + 1] : prev.filter((n) => n !== i + 1));
            }} />
            {check}
          </label>
        ))}
      </fieldset>
      <label className="block space-y-1 text-xs text-secondary">
        <span>你运行的测试命令（隐藏密钥和个人信息）</span>
        <Input value={command} maxLength={1000} disabled={saving} onChange={(e) => setCommand(e.target.value)} placeholder="例如：mvn test" />
      </label>
      <label className="block space-y-1 text-xs text-secondary">
        <span>实际结果、失败边界与产物说明（至少 20 字）</span>
        <Textarea value={result} maxLength={4000} disabled={saving} onChange={(e) => setResult(e.target.value)} rows={3} />
      </label>
      {error && <Banner tone="danger">{error}</Banner>}
      {saved && <p className="text-xs text-success-strong">已保存实战自评 · {saved.submitted_at.slice(0, 10)}{saved.contract_version !== contract.version ? "（验收项已更新，请重新核对）" : ""}</p>}
      <Button variant="secondary" loading={saving} disabled={!ready} onClick={() => void save()}>保存实战自评</Button>
      {contract.sources.length > 0 && <p className="text-xs text-secondary">参考文档：{contract.sources.map((url, i) => <a key={url} className="ml-2 text-primary underline" href={url} target="_blank" rel="noreferrer">来源 {i + 1}</a>)}</p>}
    </div>
  );
}
