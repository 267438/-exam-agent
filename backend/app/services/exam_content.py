"""只读内容包；题目与微课必须有匹配内容哈希的真实人工发布记录。"""
import hashlib
import json
from fractions import Fraction
from pathlib import Path

CONTENT_DIR = Path(__file__).resolve().parents[3] / "docs/public-courses/henan-data-foundations"


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=lambda v: v.isoformat()).encode()).hexdigest()


def arithmetic_answer(basis: dict) -> Fraction:
    values = list(map(Fraction, basis["values"]))
    op = basis["operation"]
    if op == "identity":
        return values[0]
    a, b = values
    if op == "add":
        return a + b
    if op == "subtract":
        return a - b
    if op == "multiply":
        return a * b
    if op == "growth_rate" and a > 0:
        return (b - a) / a * 100
    if op == "base" and b > -100:
        return a / (1 + b / 100)
    raise ValueError("不支持或无定义的算术依据")


def validate_package(package: dict):
    skills = {s["id"] for s in package["skills"]}
    if len(skills) != len(package["skills"]):
        raise ValueError("能力标识重复")
    seen = set()
    for q in package["questions"]:
        if q["id"] in seen or q["skill_id"] not in skills:
            raise ValueError("题号重复或能力不存在")
        seen.add(q["id"])
        options = q["options"]
        if [o["key"] for o in options] != list("ABCD") or len({o["value"] for o in options}) != 4:
            raise ValueError(f"{q['id']} 选项必须唯一且完整")
        expected = arithmetic_answer(q["arithmetic"])
        matching = [o["key"] for o in options if Fraction(o["value"]) == expected]
        if matching != [q["answer"]] or len(q["hints"]) != 2 or not q["source"]["label"]:
            raise ValueError(f"{q['id']} 答案、提示或来源校验失败")
    for lesson in package["lessons"]:
        if lesson["skill_id"] not in skills or not lesson["markdown"].strip():
            raise ValueError("微课能力或正文缺失")


class ExamContent:
    def __init__(self, directory: Path = CONTENT_DIR):
        self.directory = directory

    def load(self):
        package = json.loads((self.directory / "content.json").read_text(encoding="utf-8"))
        validate_package(package)
        release_path = self.directory / "release.json"
        release = json.loads(release_path.read_text(encoding="utf-8")) if release_path.exists() else {}
        def approved(group, identity, item):
            record = release.get(group, {}).get(identity, {})
            return bool(record.get("human_reviewed") is True and record.get("reviewer") and record.get("reviewed_at") and record.get("sha256") == digest(item))
        questions = [q for q in package["questions"] if approved("questions", q["id"], q) and q["review_status"] not in ("disputed", "retired")]
        lessons = {l["skill_id"]: l for l in package["lessons"] if approved("lessons", l["skill_id"], l)}
        return {"title": package["title"], "skills": package["skills"], "questions": questions,
                "lessons": lessons, "version": digest({"package": package, "release": release}),
                "unpublished_count": len(package["questions"]) - len(questions)}

    def catalog(self):
        data = self.load()
        return {"title": data["title"], "content_version": data["version"],
                "available_questions": len(data["questions"]), "unpublished_count": data["unpublished_count"],
                "skills": [{**s, "available": s["id"] in data["lessons"] and any(q["skill_id"] == s["id"] for q in data["questions"])} for s in data["skills"]],
                "future_skills": ["比重与平均数", "言语理解", "判断推理", "申论"],
                "notice": "题目为AI辅助原创，发布前需真实人工核验；未来考试日期未确认。"}


exam_content = ExamContent()
