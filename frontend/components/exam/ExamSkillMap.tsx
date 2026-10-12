import Card from "@/components/ui/Card";
import Badge from "@/components/ui/Badge";
import type { ExamCatalog, ExamProgress } from "@/types/exam";

export default function ExamSkillMap({ catalog, progress, compact = false, actions }: { catalog: ExamCatalog; progress: ExamProgress; compact?: boolean; actions?: React.ReactNode }) {
  return <Card title={compact ? "能力证据" : "能力地图"} actions={actions}>
    <ol className="space-y-5">
      {catalog.skills.map((skill, index) => {
        const evidence = progress.skills.find(s => s.id === skill.id);
        return <li key={skill.id} className="border-l-2 border-line pl-4">
          <p className="font-semibold">{index + 1}. {skill.title}</p>
          {!compact && <p className="mt-1 text-sm text-secondary">{skill.outcome}</p>}
          <div className="mt-2"><Badge tone={!skill.available ? "neutral" : evidence?.state === "delayed" ? "green" : "blue"}>{!skill.available ? "待人工发布" : evidence?.state_label ?? "未测"}</Badge></div>
          {skill.available && <p className="mt-2 text-xs text-muted">独立首答 {evidence?.independent_correct ?? 0} / {evidence?.independent_total ?? 0} · 隔天新题 {evidence?.delayed_correct ?? 0} / {evidence?.delayed_total ?? 0}</p>}
          {!compact && skill.available && <p className="mt-1 text-xs text-muted">辅助 {evidence?.assisted_total ?? 0} 次 · 重复 {evidence?.repeat_total ?? 0} 次{evidence?.median_seconds != null ? ` · 有效耗时中位数 ${evidence.median_seconds} 秒` : " · 有效计时不足5题，暂不比较速度"}</p>}
          {evidence?.sample_insufficient && <p className="mt-1 text-xs text-muted">样本不足，继续收集证据</p>}
          {!compact && skill.prerequisites.length > 0 && <p className="mt-1 text-xs text-muted">先修：{skill.prerequisites.map(id => catalog.skills.find(s => s.id === id)?.title).join("、")}</p>}
        </li>;
      })}
    </ol>
    {!compact && <div className="mt-6 border-t border-line pt-4 text-sm text-muted">
      <p>后续范围 · 本版未覆盖</p>
      <div className="mt-2 flex flex-wrap gap-2">{catalog.future_skills.map(s => <Badge key={s}>{s}</Badge>)}</div>
    </div>}
  </Card>;
}
