/** 单条错题记录 */
export interface WrongQuestion {
  id: number;
  question: string;
  user_answer: string;
  correct_answer: string;
  module: string;
  error_reason: string;
  analysis: string;
  avoidance_tip: string;
  mastery_level: 0 | 1 | 2;
  created_at: string;
  updated_at: string;
}

/** 创建错题请求 */
export interface WrongQuestionCreate {
  question: string;
  user_answer?: string;
  correct_answer?: string;
  module?: string;
  error_reason?: string;
  analysis?: string;
  avoidance_tip?: string;
}

/** 更新错题请求（所有字段可选） */
export interface WrongQuestionUpdate {
  question?: string;
  user_answer?: string;
  correct_answer?: string;
  module?: string;
  error_reason?: string;
  analysis?: string;
  avoidance_tip?: string;
  mastery_level?: 0 | 1 | 2;
}

/** 错题列表响应（分页） */
export interface WrongQuestionListResponse {
  items: WrongQuestion[];
  total: number;
  page: number;
  page_size: number;
}

/** 错题列表查询参数 */
export interface WrongQuestionQuery {
  module?: string;
  mastery_level?: 0 | 1 | 2;
  /** 1 = 只取已到复习日的学习错题 */
  due?: number;
  page?: number;
  page_size?: number;
}
