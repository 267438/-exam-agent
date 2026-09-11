export type ModuleType =
  | "通用"
  | "行测"
  | "申论"
  | "错题复盘"
  | "学习计划"
  | "资料总结"
  | "大模型学习";

export type StageType = "基础学习" | "强化刷题" | "冲刺模考" | "申论专项";

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface ChatRequest {
  module: ModuleType;
  stage: StageType | null;
  message: string;
  history: ChatMessage[];
}

export interface ChatResponse {
  reply: string;
  module: string;
}
