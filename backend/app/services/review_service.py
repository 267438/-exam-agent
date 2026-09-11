"""错题复盘服务：接真实 LLM 分析并落库。

分层约束（不许破）：**Agent 只返回文本，保存动作留在本层**。
第一期**不做**间隔重复调度，只保证「分析过的题能被查出来」。
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.agents.runtime import run_chat_agent
from app.repositories.wrong_question_repository import WrongQuestionRepository
from app.schemas.review_schema import ReviewAnalyzeRequest
from app.services.profile_service import profile_service

# 与 review_prompt 里给定的错误原因分类保持一致
ERROR_KEYWORDS = (
    "知识点不熟",
    "审题失误",
    "计算错误",
    "方法不当",
    "时间分配不合理",
    "选项辨析不清",
)


def _first_keyword(text: str) -> str | None:
    """返回文本中**出现位置最靠前**的标准错因（模型通常把主因写在前面）。"""
    best: tuple[int, str] | None = None
    for keyword in ERROR_KEYWORDS:
        pos = text.find(keyword)
        if pos != -1 and (best is None or pos < best[0]):
            best = (pos, keyword)
    return best[1] if best is not None else None


def extract_error_type(analysis: str) -> str:
    """从分析文本里抽出错误原因。

    三级兜底（全部基于 ``【错误原因】`` 小节，避免把「正确方法」里的词误当错因）：

    1. 小节里出现的标准分类关键词（取文本位置最靠前的那个，即模型认定的主因）
    2. 小节首行 —— **仅当它足够短（≤ 12 字）** 时才采纳，否则视为「一句描述」而非归类
    3. 没有该小节时，退一步在全文里找标准分类关键词

    都抽不到一律返回 ``"未分类"``。第一期不上 JSON mode：宁可粗糙，也不让一句长描述污染错因列。
    """
    text = analysis or ""
    section_match = re.search(r"【错误原因】([\s\S]*?)(?=\n\s*【|$)", text)
    section = section_match.group(1) if section_match else ""

    if section.strip():
        keyword = _first_keyword(section)
        if keyword:
            return keyword

        first_line = next((line.strip() for line in section.splitlines() if line.strip()), "")
        cleaned = re.sub(r"^[#>*\-\s\d.、（）()]+", "", first_line).replace("*", "").strip()
        cleaned = cleaned.strip(" ：:　")
        if cleaned and len(cleaned) <= 12:
            return cleaned[:50]
        return "未分类"

    return _first_keyword(text) or "未分类"


class ReviewService:
    """错题复盘管理服务。"""

    def analyze(self, db: Session, user_id: str, request: ReviewAnalyzeRequest) -> dict:
        """分析错题 → 抽取错因 → 落库 → 返回。"""
        profile = profile_service.get_profile(db, user_id)

        user_input = (
            "请按错题复盘模板分析下面这道错题。\n"
            f"【题目】{request.question}\n"
            f"【我的答案】{request.user_answer or '（未填写）'}\n"
            f"【正确答案】{request.correct_answer or '（未填写）'}\n"
            f"【所属模块】{request.module}"
        )

        analysis = run_chat_agent(
            "错题复盘",
            user_input,
            {
                "stage": None,
                "profile": profile.model_dump() if profile else None,
                "enable_learning_tools": False,
            },
        )
        error_type = extract_error_type(analysis)

        row = WrongQuestionRepository(db).save(
            user_id,
            {
                "question": request.question,
                "user_answer": request.user_answer,
                "correct_answer": request.correct_answer,
                "module": request.module,
                "error_type": error_type,
                "analysis": analysis,
            },
        )
        return {
            "analysis": analysis,
            "error_type": error_type,
            "question_id": row.id,
        }

    def get_recent_reviews(
        self, db: Session, user_id: str = "default", limit: int = 5
    ) -> list[dict]:
        """最近 N 条错题（供聊天注入）。"""
        return [
            row.to_dict()
            for row in WrongQuestionRepository(db).get_by_user_id(user_id, limit=limit)
        ]


review_service = ReviewService()
