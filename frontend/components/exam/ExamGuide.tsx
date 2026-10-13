"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import Banner from "@/components/ui/Banner";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import { getExamGuide } from "@/services/examService";
import type { ExamGuideDocument, ExamGuideFact, ExamGuideSection } from "@/types/exam";

function Sources({ ids, facts }: { ids: string[]; facts: Map<string, ExamGuideFact> }) {
  const rows = ids.flatMap(id => {
    const fact = facts.get(id);
    return fact ? [fact] : [];
  });
  if (rows.length === 0) return null;
  return (
    <ul className="mt-3 space-y-2">
      {rows.map(fact => (
        <li key={fact.id} className="text-sm leading-relaxed">
          <p>{fact.text}</p>
          <p className="mt-1 text-xs text-muted">
            {fact.published_on} · {fact.source_label} ·{" "}
            <a className="text-primary underline" href={fact.source_url} target="_blank" rel="noreferrer">查看来源</a>
          </p>
        </li>
      ))}
    </ul>
  );
}

function PublishedGuide({ guide }: { guide: ExamGuideDocument }) {
  const facts = new Map(guide.facts.map(fact => [fact.id, fact]));
  return (
    <>
      <Banner tone="info">{guide.disclaimer}</Banner>
      <Banner>{guide.cycle_note}</Banner>
      <nav aria-label="须知目录" className="flex flex-wrap gap-x-4 gap-y-2 text-sm">
        {guide.sections.map(section => (
          <a key={section.id} className="text-primary underline" href={`#guide-${section.id}`}>{section.title}</a>
        ))}
      </nav>
      {guide.sections.map(section => <SectionCard key={section.id} section={section} facts={facts} />)}
    </>
  );
}

function SectionCard({ section, facts }: { section: ExamGuideSection; facts: Map<string, ExamGuideFact> }) {
  return (
    <Card id={`guide-${section.id}`} title={section.title} className="scroll-mt-20">
      {section.paragraphs.map(text => <p key={text} className="mb-3 text-sm leading-relaxed text-secondary last:mb-0">{text}</p>)}
      {section.bullets.length > 0 && (
        <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed">
          {section.bullets.map(text => <li key={text}>{text}</li>)}
        </ul>
      )}
      <Sources ids={section.fact_ids} facts={facts} />
      {section.steps.length > 0 && (
        <ol className="mt-4 space-y-4">
          {section.steps.map((step, index) => (
            <li key={step.title} className="border-b border-line pb-4 last:border-b-0 last:pb-0">
              <p className="font-medium">{index + 1}. {step.title}</p>
              <p className="mt-1 text-sm leading-relaxed text-secondary">{step.text}</p>
              <Sources ids={step.fact_ids} facts={facts} />
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

export default function ExamGuide() {
  const [guide, setGuide] = useState<ExamGuideDocument | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const load = useCallback(() => {
    setLoading(true);
    setError("");
    setGuide(null);
    getExamGuide()
      .then(data => { setGuide(data); setError(""); })
      .catch(reason => {
        setGuide(null);
        setError(reason instanceof Error ? reason.message : "须知加载失败");
      })
      .finally(() => setLoading(false));
  }, []);
  useEffect(() => {
    let cancelled = false;
    getExamGuide()
      .then(data => { if (!cancelled) { setGuide(data); setError(""); } })
      .catch(reason => {
        if (!cancelled) {
          setGuide(null);
          setError(reason instanceof Error ? reason.message : "须知加载失败");
        }
      })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);

  let body;
  if (loading) body = <Banner>正在读取小白须知…</Banner>;
  else if (error || !guide) {
    body = <Banner tone="danger">{error || "须知加载失败"}<Button variant="secondary" onClick={() => void load()}>重试</Button></Banner>;
  } else if (!guide.available) body = <Banner>{guide.notice}</Banner>;
  else body = <PublishedGuide guide={guide} />;

  return (
    <div className="space-y-6">
      {body}
      <Link className="inline-block text-sm text-primary underline" href="/exam">返回考公专项</Link>
    </div>
  );
}
