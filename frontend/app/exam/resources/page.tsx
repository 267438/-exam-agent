import type { Metadata } from "next";
import Link from "next/link";
import { verifySession } from "@/app/lib/dal";
import Banner from "@/components/ui/Banner";
import Card from "@/components/ui/Card";
import { EXAM_RESOURCES, EXAM_RESOURCE_CHECKED_ON } from "@/lib/examResources";

export const metadata: Metadata = { title: "花生十三资料导航 · 考公专项" };

export default async function ExamResourcesPage() {
  await verifySession();
  return <div className="space-y-6">
    <Link className="text-sm text-primary underline" href="/exam">← 返回考公专项</Link>
    <header>
      <p className="text-sm text-secondary">河南省考 · 资料分析补充资料</p>
      <h1 className="mt-2 font-kai text-3xl">花生十三资料导航</h1>
      <p className="mt-3 text-sm leading-relaxed text-secondary">先完成本站基础微课，再按遇到的问题选看。这里整理本人账号的公开视频、课程目录和讲义线索，原内容在来源网站打开。</p>
      <p className="mt-2 text-xs text-muted">检索核对日期：{EXAM_RESOURCE_CHECKED_ON} · 已核对页面标题与发布者，未逐段核对视频正文。</p>
    </header>
    <Banner>本站尚未取得可核验的完整官方讲义 PDF。下列资料属于补充入口；阅读或观看不计入今日预算、任务完成或独立作答证据。</Banner>
    <Card title="按当前学习节点选资料">
      <ol className="list-decimal space-y-3 pl-5 text-sm leading-relaxed">
        <li><span className="font-semibold">读表、单位与时期：</span>先学本站原有微课。本次未找到足以直接替换它的官方入门讲义；大数计算视频作为后续选看。</li>
        <li><span className="font-semibold">增长量与增长率：</span>区分清楚所求量后，可选看 <a className="text-primary underline" href="#resource-shares-practice">415份数法练习</a>。</li>
        <li><span className="font-semibold">现期与基期：</span>可选看 <a className="text-primary underline" href="#resource-allocation">假设分配法讲解</a>，再按需看 <a className="text-primary underline" href="#resource-negative-growth">负增长率答疑</a>。</li>
      </ol>
      <p className="mt-4 text-xs text-muted">这份对应关系是本站按题名与课程目录做的选材建议。比重、平均数、言语和判断仍不属于当前已开放的训练节点。</p>
    </Card>
    {EXAM_RESOURCES.map(resource => <Card key={resource.id} id={`resource-${resource.id}`} title={resource.title} className="scroll-mt-20">
      <p className="text-xs text-muted">{resource.kind} · {resource.publisher}{resource.publishedOn && ` · 发布于 ${resource.publishedOn}`}</p>
      <p className="mt-3 text-sm leading-relaxed">{resource.use}</p>
      <p className="mt-2 text-sm leading-relaxed text-secondary">{resource.access}</p>
      <a className="mt-3 inline-block text-sm text-primary underline" href={resource.url} target="_blank" rel="noopener noreferrer">在来源网站打开（新窗口） ↗</a>
    </Card>)}
    <p className="text-xs leading-relaxed text-muted">三节本站原创增强讲义已由 fdd 人工核验并发布，新安排的学习任务使用增强稿；已有任务保留原讲义快照。原站资料仍作为选看补充。</p>
  </div>;
}
