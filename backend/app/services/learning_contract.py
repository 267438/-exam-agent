"""只读课程契约：公开题评分依据、连续项目目标与实战验收。"""

from functools import lru_cache
import json
from pathlib import Path


@lru_cache(maxsize=1)
def _contract() -> dict:
    path = Path(__file__).resolve().parents[3] / "docs" / "ai-learning" / "course-contract.json"
    return json.loads(path.read_text(encoding="utf-8"))


def day_contract(day: int, course_slug: str) -> dict:
    if course_slug != "agent-learning":
        return {}
    data = _contract()
    item = next((d for d in data["days"] if d["day"] == day), None)
    if item is None:
        return {}
    return {
        **item, "project": data["project"], "interfaces": data["interfaces"],
        "version": data["version"], "environment": data["environment"],
        "teaching_rules": data.get("teaching_rules", []),
    }


@lru_cache(maxsize=1)
def _java_basics_quiz_rules() -> dict:
    path = Path(__file__).resolve().parents[3] / "docs" / "public-courses" / "java-basics" / "quiz-rules.json"
    return json.loads(path.read_text(encoding="utf-8"))["quiz_rules"]


def public_quiz_rules(day: int, course_slug: str) -> dict[int, dict]:
    """公开课选择题的确定性判分依据；未维护答案的课程返回空（整题交模型判）。"""
    if course_slug == "agent-learning":
        source = _contract()["quiz_rules"]
    elif course_slug == "java-basics":
        source = _java_basics_quiz_rules()
    else:
        return {}
    return {int(k): v for k, v in source.get(str(day), {}).items()}
