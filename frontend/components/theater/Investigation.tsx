"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";

import { useAuth } from "@/components/layout/AuthContext";
import Button from "@/components/ui/Button";
import {
  newRequestId,
  readTheaterDraft,
  removeTheaterDraft,
  saveTheaterDraft,
  theaterDraftKey,
} from "@/lib/theaterDrafts";
import { ApiError } from "@/services/http";
import {
  abandonTheaterRun,
  advanceTheaterRun,
  finishTheaterRun,
  getTheaterRun,
  recordTheaterEvent,
  submitTheaterDecision,
} from "@/services/theaterService";
import type { TheaterRun } from "@/types/theater";

import { useTheaterMotion } from "./useTheaterMotion";

export default function Investigation({ runId, userId }: { runId: string; userId: string }) {
  const router = useRouter();
  const { me } = useAuth();
  const owner = me?.id || userId;
  const motion = useTheaterMotion();
  const [run, setRun] = useState<TheaterRun | null>(null);
  const [error, setError] = useState("");
  const [conflict, setConflict] = useState("");
  const [unsent, setUnsent] = useState("");
  const [choiceId, setChoiceId] = useState("");
  const [reason, setReason] = useState("");
  const [sending, setSending] = useState(false);
  const [readingId, setReadingId] = useState<string | null>(null);
  const [evidenceId, setEvidenceId] = useState("");
  const [hintOpen, setHintOpen] = useState(false);
  const [confirmAbandon, setConfirmAbandon] = useState(false);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const requestRef = useRef<{ action: string; id: string } | null>(null);
  const seenScene = useRef("");

  function draftKey(sceneId: string) {
    return theaterDraftKey(owner, runId, sceneId);
  }

  function applyRun(next: TheaterRun, keepDraft = false) {
    setRun(next);
    setReadingId(null);
    const saved = next.scene.submission;
    if (saved) {
      setChoiceId(saved.choice_id);
      setReason(saved.reason);
      removeTheaterDraft(draftKey(next.scene.id));
    } else if (!keepDraft) {
      const draft = readTheaterDraft(draftKey(next.scene.id));
      setChoiceId(draft?.choiceId || "");
      setReason(draft?.reason || "");
    }
    setHintOpen(next.scene.hint_used);
    setEvidenceId((current) => next.evidence.some((item) => item.id === current) ? current : next.evidence.at(-1)?.id || "");
  }

  function load() {
    setError("");
    getTheaterRun(runId).then((next) => applyRun(next)).catch((reason: unknown) => {
      setError(reason instanceof ApiError ? reason.message : "加载失败，可以重试。");
    });
  }

  useEffect(() => {
    let cancelled = false;
    getTheaterRun(runId)
      .then((next) => {
        if (!cancelled) applyRun(next);
      })
      .catch((reasonCaught: unknown) => {
        if (!cancelled) setError(reasonCaught instanceof ApiError ? reasonCaught.message : "加载失败，可以重试。");
      });
    return () => {
      cancelled = true;
    };
    // applyRun 读取当前草稿键，只在换局时重新拉取。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);

  useEffect(() => {
    if (!run || run.scene.submission) return;
    saveTheaterDraft(theaterDraftKey(owner, runId, run.scene.id), { choiceId, reason });
  }, [choiceId, reason, run, owner, runId]);

  useEffect(() => {
    if (!run) return;
    if (seenScene.current && seenScene.current !== run.current_scene_id) {
      titleRef.current?.focus();
    }
    seenScene.current = run.current_scene_id;
  }, [run]);

  function requestId(action: string) {
    if (requestRef.current?.action === action) return requestRef.current.id;
    const id = newRequestId();
    requestRef.current = { action, id };
    return id;
  }

  function fail(reason: unknown, action: string) {
    if (reason instanceof ApiError && reason.code === "revision_conflict") {
      setConflict(reason.message);
      setUnsent(reasonText());
      return;
    }
    requestRef.current = null;
    if (reason instanceof ApiError) setError(reason.message);
    else setError(action === "load" ? "加载失败，可以重试。" : "未保存。选择和文字还在，网络恢复后可以再提交。");
  }

  function reasonText() {
    return reason.trim();
  }

  async function submit() {
    if (!run || !choiceId || sending) return;
    setSending(true);
    setError("");
    const action = `decision:${run.scene.id}:${choiceId}:${reasonText()}`;
    try {
      const next = await submitTheaterDecision(run.id, {
        choice_id: choiceId,
        reason: reasonText(),
        expected_revision: run.revision,
        client_request_id: requestId(action),
      });
      requestRef.current = null;
      setConflict("");
      applyRun(next);
    } catch (reasonCaught: unknown) {
      fail(reasonCaught, "save");
    } finally {
      setSending(false);
    }
  }

  async function advance() {
    if (!run || sending) return;
    setSending(true);
    setError("");
    try {
      const next = await advanceTheaterRun(run.id, {
        expected_revision: run.revision,
        client_request_id: requestId(`advance:${run.current_scene_id}`),
      });
      requestRef.current = null;
      applyRun(next);
    } catch (reasonCaught: unknown) {
      fail(reasonCaught, "save");
    } finally {
      setSending(false);
    }
  }

  async function finish() {
    if (!run || sending) return;
    setSending(true);
    setError("");
    try {
      await finishTheaterRun(run.id, {
        expected_revision: run.revision,
        client_request_id: requestId(`finish:${run.id}`),
      });
      requestRef.current = null;
      router.push(`/theater/runs/${run.id}/recap`);
    } catch (reasonCaught: unknown) {
      fail(reasonCaught, "save");
      setSending(false);
    }
  }

  async function abandon() {
    if (!run || sending) return;
    setSending(true);
    try {
      await abandonTheaterRun(run.id);
      router.push("/theater");
    } catch (reasonCaught: unknown) {
      fail(reasonCaught, "save");
      setSending(false);
    }
  }

  async function openEvidence(id: string) {
    setEvidenceId(id);
    if (!run) return;
    const item = run.evidence.find((entry) => entry.id === id);
    if (!item || item.opened) return;
    try {
      const next = await recordTheaterEvent(run.id, { kind: "evidence_opened", evidence_id: id, client_request_id: newRequestId() });
      setRun(next);
    } catch {
      setError("证据正文还在，但已读标记没有保存。");
    }
  }

  function onEvidenceKey(event: KeyboardEvent<HTMLDivElement>) {
    if (!run || (event.key !== "ArrowDown" && event.key !== "ArrowUp" && event.key !== "ArrowRight" && event.key !== "ArrowLeft")) return;
    event.preventDefault();
    const index = Math.max(0, run.evidence.findIndex((item) => item.id === evidenceId));
    const delta = event.key === "ArrowDown" || event.key === "ArrowRight" ? 1 : -1;
    const next = run.evidence[(index + delta + run.evidence.length) % run.evidence.length];
    if (next) void openEvidence(next.id);
  }

  async function revealHint() {
    setHintOpen(true);
    if (!run || run.scene.hint_used) return;
    try {
      const next = await recordTheaterEvent(run.id, {
        kind: "hint_used",
        scene_id: run.scene.id,
        client_request_id: newRequestId(),
      });
      setRun(next);
      setHintOpen(true);
    } catch {
      setError("提示已经展开，但使用记录没有保存。");
    }
  }

  if (!run) {
    return error ? (
      <p role="alert" className="text-sm text-danger-strong">{error} <button type="button" className="underline" onClick={load}>重试</button></p>
    ) : <p className="text-sm text-muted">正在回到现场…</p>;
  }

  const past = readingId ? run.history.find((item) => item.id === readingId) : null;
  const evidence = run.evidence.find((item) => item.id === evidenceId) || run.evidence[0];
  const closed = run.status !== "active" || run.suspended;

  return (
    <div className="min-w-0">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs tracking-widest text-muted">{run.kicker}</p>
          <h1 className="mt-1 font-kai text-3xl text-ink">{run.title}</h1>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="rounded-md px-3 py-2 text-sm text-secondary hover:bg-hover" aria-pressed={motion.paused} onClick={motion.toggle}>
            {motion.paused ? "开启动效" : "暂停动效"}
          </button>
          <Link href="/theater" className="rounded-md border border-line-strong px-3 py-2 text-sm">暂离，稍后继续</Link>
        </div>
      </div>

      {run.replay && <p className="mb-3 rounded-xl border border-line bg-primary-subtle px-4 py-3 text-sm">{run.replay_note}</p>}
      {run.suspended && <p role="alert" className="mb-3 rounded-xl border border-warning-border bg-warning-subtle px-4 py-3 text-sm text-warning-strong">这个案例已停用，已保存的记录仍可查看。</p>}
      {run.status === "abandoned" && <p className="mb-3 text-sm text-secondary">这局已经放弃，选择和文字仍保留。</p>}
      {conflict && (
        <div role="alert" className="mb-3 rounded-xl border border-warning-border bg-warning-subtle px-4 py-3 text-sm text-warning-strong">
          <p>{conflict}</p>
          {unsent && <p className="mt-1">这一页还留着未提交的文字：{unsent}</p>}
          <button type="button" className="mt-2 underline" onClick={() => { setConflict(""); load(); }}>刷新继续</button>
        </div>
      )}
      {error && <p role="alert" className="mb-3 text-sm text-danger-strong">{error}</p>}

      <div className="grid min-w-0 gap-4 lg:grid-cols-[210px_minmax(0,1fr)_290px] lg:items-start">
        <ol className="order-1 flex gap-2 overflow-x-auto lg:col-start-1 lg:row-start-1 lg:block lg:space-y-2" aria-label="调查进程">
          {run.scenes.map((scene, index) => (
            <li key={scene.id}>
              <button
                type="button"
                disabled={scene.state === "waiting"}
                aria-current={scene.state === "current" ? "step" : undefined}
                onClick={() => setReadingId(scene.state === "done" ? scene.id : null)}
                className={`min-w-36 rounded-xl border px-3 py-2 text-left text-sm lg:w-full ${scene.state === "current" ? "border-primary bg-primary-subtle" : "border-line bg-surface"} disabled:opacity-60`}
              >
                <span className="font-mono text-xs text-muted">{String(index + 1).padStart(2, "0")}</span>
                <span className="mt-1 block font-medium">{scene.name}</span>
                <span className="text-xs text-secondary">{scene.state === "done" ? "行动已记录" : scene.state === "current" ? "正在进行" : "等待现场推进"}</span>
              </button>
            </li>
          ))}
        </ol>

        <div className="order-2 rounded-xl border border-line bg-surface px-4 py-3 text-sm lg:col-start-1 lg:row-start-2">
          <p className="font-medium">你的任务</p>
          <p className="mt-1 text-secondary">{run.task}</p>
          <p className="mt-2 text-muted">故事时间 {run.story_time}。{run.timer_note}</p>
        </div>

        <section className="theater-enter order-3 min-w-0 rounded-[14px] border border-line bg-surface p-5 sm:p-6 lg:col-start-2 lg:row-start-1">
          {past ? (
            <div>
              <p className="text-xs tracking-widest text-muted">已完成 · {past.name}</p>
              <h2 ref={titleRef} tabIndex={-1} className="mt-2 text-xl font-semibold outline-none">{past.title}</h2>
              <p className="mt-3 text-sm leading-7"><span className="text-muted">{run.colleague}：</span>{past.message}</p>
              <p className="mt-4 text-sm">当时的选择：{past.choice_label}</p>
              {past.reason && <p className="mt-2 text-sm text-secondary">你的说明：{past.reason}</p>}
              <p className="theater-expand mt-3 text-sm leading-7" aria-live="polite">{past.consequence}</p>
              <button type="button" className="mt-4 text-sm text-primary" onClick={() => setReadingId(null)}>回到当前幕</button>
              <p className="mt-5 text-xs text-muted">{run.disclaimer}</p>
            </div>
          ) : (
            <div>
              <p className="text-xs tracking-widest text-muted">第 {run.scene.index} 幕 / {run.scene.name}</p>
              <h2 ref={titleRef} tabIndex={-1} className="mt-2 text-xl font-semibold outline-none">{run.scene.title}</h2>
              <p className="mt-3 text-sm leading-7"><span className="text-muted">{run.colleague}：</span>{run.scene.message}</p>
            </div>
          )}
        </section>

        <aside className="order-4 min-w-0 lg:col-start-3 lg:row-span-3 lg:row-start-1">
          <details open className="theater-evidence-drawer rounded-[14px] border border-line bg-surface p-4">
            <summary className="text-sm font-semibold">证据夹</summary>
            <p className="mt-1 text-xs text-muted">已读只表示打开过，不等于掌握。</p>
            <div role="listbox" aria-label="证据夹" className="mt-3 flex gap-2 overflow-x-auto lg:block lg:space-y-2" onKeyDown={onEvidenceKey}>
              {run.evidence.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  role="option"
                  aria-selected={item.id === evidence?.id}
                  onClick={() => void openEvidence(item.id)}
                  className={`min-w-40 rounded-lg border px-3 py-2 text-left text-sm lg:w-full ${item.id === evidence?.id ? "border-primary bg-primary-subtle" : "border-line"} ${item.fresh ? "theater-evidence" : ""}`}
                >
                  <span className="font-mono text-xs">{item.id}</span>
                  <span className="mt-1 block">{item.name}</span>
                  <span className="text-xs text-secondary">{item.opened ? "已读" : "未读"}{item.fresh ? " · 新证据" : ""}</span>
                </button>
              ))}
            </div>
            {evidence && (
              <article className="mt-4 min-w-0">
                <h3 className="font-medium">{evidence.name}</h3>
                <p className="mt-2 text-sm leading-7 whitespace-pre-line break-words">{evidence.text}</p>
                <pre className="mt-3 max-w-full overflow-x-auto rounded-lg bg-subtle p-3 text-xs leading-5 whitespace-pre-wrap break-words">{evidence.code}</pre>
                <p className="mt-2 text-xs text-muted">{evidence.foot}</p>
              </article>
            )}
          </details>
        </aside>

        {!past && (
          <section className="order-5 min-w-0 rounded-[14px] border border-line bg-surface p-5 sm:p-6 lg:col-start-2 lg:row-start-2">
            <p className="text-sm font-medium">{run.scene.question}</p>
            {run.scene.submission ? (
              <div className="theater-expand mt-4 rounded-xl border border-line bg-page px-4 py-3 text-sm" aria-live="polite">
                <p>已选择：{run.scene.submission.choice_label}</p>
                {run.scene.submission.reason && <p className="mt-2 text-secondary">你的说明：{run.scene.submission.reason}</p>}
                <p className="mt-3 leading-7">{run.scene.submission.consequence}</p>
              </div>
            ) : (
              <fieldset className="mt-4 space-y-2" disabled={closed || sending}>
                <legend className="sr-only">{run.scene.question}</legend>
                {run.scene.options.map((option) => (
                  <label key={option.id} className={`block cursor-pointer rounded-xl border px-4 py-3 text-sm transition-colors duration-150 ${choiceId === option.id ? "border-primary bg-primary-subtle" : "border-line bg-surface"}`}>
                    <input
                      type="radio"
                      name="theater-choice"
                      className="mr-2"
                      checked={choiceId === option.id}
                      onChange={() => setChoiceId(option.id)}
                    />
                    <span className="font-medium">{option.label}</span>
                    {choiceId === option.id && <span className="ml-2 text-xs text-primary">已选择</span>}
                    <span className="mt-1 block pl-6 text-secondary">{option.detail}</span>
                  </label>
                ))}
              </fieldset>
            )}

            {!run.scene.submission && (
              <label className="mt-4 block text-sm">
                {run.scene.reason_label}
                <textarea
                  value={reason}
                  maxLength={2000}
                  placeholder={run.scene.reason_placeholder}
                  onChange={(event) => setReason(event.target.value)}
                  className="mt-2 min-h-24 w-full rounded-xl border border-line bg-page px-3 py-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
                />
              </label>
            )}

            <div className="mt-3">
              {hintOpen ? (
                <p className="rounded-xl bg-subtle px-3 py-2 text-sm text-secondary">{run.scene.hint}</p>
              ) : (
                <button type="button" className="text-sm text-primary" onClick={() => void revealHint()}>展开固定提示</button>
              )}
            </div>

            <div className="mt-5">
              {run.scene.can_submit && (
                <Button type="button" disabled={!choiceId || sending} onClick={() => void submit()}>提交这一幕</Button>
              )}
              {run.awaiting_advance && (
                <Button type="button" disabled={sending} onClick={() => void advance()}>进入下一幕</Button>
              )}
              {run.awaiting_finish && (
                <Button type="button" disabled={sending} onClick={() => void finish()}>完成交接并查看复盘</Button>
              )}
              {run.status === "completed" && (
                <Link href={`/theater/runs/${run.id}/recap`} className="inline-flex rounded-md bg-primary px-4 py-2 text-sm font-medium text-white">查看复盘</Link>
              )}
            </div>
            <p className="mt-5 text-xs text-muted">{run.disclaimer}</p>
          </section>
        )}
      </div>

      {run.status === "active" && !run.suspended && (
        <div className="mt-4">
          {confirmAbandon ? (
            <p className="text-sm text-secondary">
              确认放弃？这条记录会保留，但不能继续提交。
              <button type="button" className="ml-3 text-danger" onClick={() => void abandon()}>确认放弃</button>
              <button type="button" className="ml-3" onClick={() => setConfirmAbandon(false)}>取消</button>
            </p>
          ) : (
            <button type="button" className="text-sm text-muted" onClick={() => setConfirmAbandon(true)}>放弃这局</button>
          )}
        </div>
      )}
    </div>
  );
}
