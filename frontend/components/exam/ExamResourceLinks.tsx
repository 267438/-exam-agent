import Link from "next/link";
import { resourcesForSkill } from "@/lib/examResources";

/** 只挂在学习任务中，避免在诊断、先回忆和延迟检验前提示解法。 */
export default function ExamResourceLinks({ skillId }: { skillId: string }) {
  const resources = resourcesForSkill(skillId);
  if (resources.length === 0) return null;
  return <details className="rounded-lg border border-line bg-surface p-5">
    <summary className="cursor-pointer font-medium">选看：花生十三相关资料</summary>
    <p className="mt-3 text-xs leading-relaxed text-secondary">学完本节后按需补充，观看时间另留。仅核对页面信息，未逐段核验视频；观看不计作答证据。</p>
    <ul className="mt-3 space-y-2 text-sm">
      {resources.map(resource => <li key={resource.id}><a className="text-primary underline" href={resource.url} target="_blank" rel="noopener noreferrer">{resource.title} ↗</a><p className="mt-1 text-xs text-muted">{resource.use}</p></li>)}
    </ul>
    <Link className="mt-3 inline-block text-sm text-primary underline" href="/exam/resources">查看来源与讲义获取说明</Link>
  </details>;
}
