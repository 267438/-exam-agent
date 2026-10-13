import { requestJson } from "@/services/http";
import type { TheaterLobbyData, TheaterRecap, TheaterRun, TheaterRunSummary } from "@/types/theater";

export function listTheaterCases() {
  return requestJson<TheaterLobbyData>("theater/cases", { fallbackMessage: "剧场暂时没有打开" });
}

export function startTheaterRun(slug: string) {
  return requestJson<TheaterRun>(`theater/cases/${slug}/runs`, {
    method: "POST",
    fallbackMessage: "这一局没有开始",
  });
}

export function listTheaterRuns(status?: string) {
  return requestJson<{ runs: TheaterRunSummary[] }>("theater/runs", {
    params: { status },
    fallbackMessage: "复盘列表没有读到",
  });
}

export function getTheaterRun(id: string) {
  return requestJson<TheaterRun>(`theater/runs/${id}`, { fallbackMessage: "这一局没有读到" });
}

export function recordTheaterEvent(
  id: string,
  body: { kind: "evidence_opened" | "hint_used"; evidence_id?: string; scene_id?: string; client_request_id: string },
) {
  return requestJson<TheaterRun>(`theater/runs/${id}/events`, {
    method: "POST",
    body,
    fallbackMessage: "这一笔没有记下",
  });
}

export function submitTheaterDecision(
  id: string,
  body: { choice_id: string; reason: string; expected_revision: number; client_request_id: string },
) {
  return requestJson<TheaterRun>(`theater/runs/${id}/decisions`, {
    method: "POST",
    body,
    fallbackMessage: "这一幕没有提交成功",
  });
}

export function advanceTheaterRun(id: string, body: { expected_revision: number; client_request_id: string }) {
  return requestJson<TheaterRun>(`theater/runs/${id}/advance`, {
    method: "POST",
    body,
    fallbackMessage: "没有进入下一幕",
  });
}

export function finishTheaterRun(id: string, body: { expected_revision: number; client_request_id: string }) {
  return requestJson<TheaterRecap>(`theater/runs/${id}/finish`, {
    method: "POST",
    body,
    fallbackMessage: "交接没有保存",
  });
}

export function abandonTheaterRun(id: string) {
  return requestJson<TheaterRun>(`theater/runs/${id}/abandon`, {
    method: "POST",
    fallbackMessage: "没有放弃成功",
  });
}

export function replayTheaterRun(id: string) {
  return requestJson<TheaterRun>(`theater/runs/${id}/replay`, {
    method: "POST",
    fallbackMessage: "没有开出新的一局",
  });
}

export function getTheaterRecap(id: string) {
  return requestJson<TheaterRecap>(`theater/runs/${id}/recap`, { fallbackMessage: "复盘没有读到" });
}
