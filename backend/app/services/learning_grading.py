"""判分边界校验；JSON 合法不代表题号、枚举和业务语义合法。"""

import re


class QuizAnswerError(ValueError):
    """学习者提交缺题、重复题或非法选项。"""


class GradingOutputError(ValueError):
    """模型输出无效，禁止写入学习状态。"""


def validate_answers(answers: list[dict], total: int) -> dict[int, str]:
    indexes = [a.get("question_index") for a in answers]
    if any(type(i) is not int for i in indexes) or sorted(indexes) != list(range(1, total + 1)):
        raise QuizAnswerError("必须按题号提交全部题目，每道题只能作答一次。")
    result = {}
    for answer in answers:
        value = answer.get("answer")
        if not isinstance(value, str) or not value.strip():
            raise QuizAnswerError("每道题都必须填写非空作答。")
        result[answer["question_index"]] = value.strip()
    return result


def grade_choice(index: int, answer: str, rule: dict) -> dict:
    match = re.match(r"^([A-D])(?:$|[\s.、:：)）])", answer.upper())
    if not match:
        raise QuizAnswerError(f"第 {index} 题请先填写一个 A/B/C/D 选项，可在其后补充理由。")
    correct = match.group(1) == rule["answer"]
    return {
        "question_index": index,
        "judgement": "正确" if correct else "错误",
        "basis": rule["explanation"],
        "reason_type": "无" if correct else "概念混淆",
        "correct_conclusion": f"{rule['answer']}：{rule['explanation']}",
    }


def validate_grades(payload: object, expected_indexes: list[int]) -> list[dict]:
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list) or any(not isinstance(i, dict) for i in items):
        raise GradingOutputError("判分结果缺少合法的 items 数组。")
    indexes = [i.get("question_index") for i in items]
    if any(type(i) is not int for i in indexes) or sorted(indexes) != sorted(expected_indexes):
        raise GradingOutputError("判分题号重复、遗漏或越界，未保存成绩，请重试。")
    for item in items:
        if item.get("judgement") not in ("正确", "部分正确", "错误", "无法判定"):
            raise GradingOutputError("判分 judgement 不合法。")
        if item.get("reason_type") not in ("知识点不熟", "审题失误", "概念混淆", "遗漏要点", "无"):
            raise GradingOutputError("判分 reason_type 不合法。")
        for key in ("basis", "correct_conclusion"):
            if not isinstance(item.get(key), str) or not item[key].strip():
                raise GradingOutputError(f"判分缺少 {key}，未保存成绩，请重试。")
    return sorted(items, key=lambda i: i["question_index"])
