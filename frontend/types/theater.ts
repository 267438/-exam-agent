export type TheaterPrerequisite = {
  met: boolean;
  label: string;
  course_slug: string;
  course_title: string;
  required_day: number;
  href: string;
};

export type TheaterCaseCard = {
  slug: string;
  version: string;
  title: string;
  kicker: string;
  summary: string;
  role: string;
  minutes: number;
  scenes: { id: string; name: string }[];
  prerequisite: TheaterPrerequisite;
  available: boolean;
  unavailable_reason: "withdrawn" | "prerequisite" | null;
  active_run: { id: string; scene_index: number; scene_count: number; scene_name: string } | null;
};

export type TheaterLobbyData = {
  notice: string | null;
  cases: TheaterCaseCard[];
  upcoming: { title: string; status: "preparing"; note: string }[];
};

export type TheaterOption = { id: string; label: string; detail: string };

export type TheaterSubmission = {
  choice_id: string;
  choice_label: string;
  reason: string;
  consequence: string;
};

export type TheaterRun = {
  id: string;
  case_slug: string;
  case_version: string;
  title: string;
  kicker: string;
  status: "active" | "completed" | "abandoned";
  revision: number;
  replay: boolean;
  replay_note: string | null;
  suspended: boolean;
  colleague: string;
  story_time: string;
  timer_note: string;
  task: string;
  disclaimer: string;
  current_scene_id: string;
  scenes: { id: string; name: string; state: "done" | "current" | "waiting" }[];
  history: {
    id: string;
    name: string;
    title: string;
    message: string;
    choice_id: string;
    choice_label: string;
    reason: string;
    consequence: string;
  }[];
  scene: {
    id: string;
    index: number;
    count: number;
    name: string;
    title: string;
    message: string;
    question: string;
    hint: string;
    hint_used: boolean;
    reason_label: string;
    reason_placeholder: string;
    options: TheaterOption[];
    submission: TheaterSubmission | null;
    can_submit: boolean;
  };
  evidence: {
    id: string;
    name: string;
    text: string;
    code: string;
    foot: string;
    opened: boolean;
    fresh: boolean;
  }[];
  awaiting_advance: boolean;
  awaiting_finish: boolean;
};

export type TheaterRecap = {
  id: string;
  case_slug: string;
  case_version: string;
  title: string;
  status: string;
  replay: boolean;
  replay_note: string | null;
  completed_at: string | null;
  ending_code: string;
  headline: string;
  summary: string;
  next_step: string;
  handoff: string;
  trail: {
    scene_id: string;
    name: string;
    choice_label: string;
    reason: string;
    evidence_ids: string[];
    consequence: string;
  }[];
  reference: { title: string; steps: { name: string; choice_label: string; note: string }[] };
  disclaimer: string;
};

export type TheaterRunSummary = {
  id: string;
  case_slug: string;
  case_version: string;
  title: string;
  status: string;
  current_scene: string;
  scene_name: string;
  replay: boolean;
  started_at: string;
  completed_at: string | null;
};
