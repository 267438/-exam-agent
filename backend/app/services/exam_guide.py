"""只读河南省考小白须知。不导入题包，不访问数据库，不抓取公告。"""
import hashlib
import json
import logging
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)
SHANGHAI = ZoneInfo("Asia/Shanghai")
GUIDE_DIR = Path(__file__).resolve().parents[3] / "docs/public-courses/henan-exam-guide"
SECTION_IDS = ("which-exam", "flow", "eligibility", "choose-position", "after-choice")
REQUIRED_FACT_IDS = (
    "recruit-plan", "age", "education", "one-position", "register-window", "prelim-not-qualification",
    "pay-window", "exam-fee", "open-ratio", "reselect-window", "ticket-window", "written-schedule",
    "written-score", "police-score", "score-window", "interview-ratio", "interview-window",
    "total-score", "police-fitness", "service-years",
)
CHOOSE_PHRASES = ("不提供职位检索", "不预测能否进面", "5:1", "3:1")
ELIGIBILITY_SENTENCE = "这里只帮助对照，是否符合条件由招录机关按当年公告和职位表判断"
BANNED = ("推荐你报", "适合报考", "预计进面", "报录比约为", "冲稳保")
UNPUBLISHED_NOTICE = "须知尚未人工核对发布"
PAST_NOTE = "2026年度报名和笔试日期已过。下面的日期只帮助理解流程，不能当作下一次报考时间；不表示整个招录流程已结束。"
CURRENT_NOTE = "以下日期只适用于 2026 年度。下一年度以河南省人事考试中心新公告为准。"
TOP_KEYS = {"exam", "edition", "title", "official_home", "reference_after", "disclaimer", "sections", "facts"}
SECTION_KEYS = {"id", "title", "paragraphs", "bullets", "steps", "fact_ids"}
STEP_KEYS = {"title", "text", "fact_ids"}
FACT_KEYS = {"id", "text", "source_label", "source_url", "published_on"}


class GuideUnavailable(Exception):
    """内容包缺失、无法读取、JSON 损坏或结构不合法。消息不含路径。"""


def digest(value) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=lambda v: v.isoformat())
    return hashlib.sha256(payload.encode()).hexdigest()


def shanghai_today(moment: datetime | None = None) -> date:
    current = moment or datetime.now(SHANGHAI)
    if current.tzinfo is None:
        raise ValueError("时间必须带时区")
    return current.astimezone(SHANGHAI).date()


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _text_list(value, label: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise ValueError(f"{label}必须是非空字符串数组，不用时为空数组")
    return value


def _id_list(value, label: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise ValueError(f"{label}必须是非空标识数组，不用时为空数组")
    return value


def validate_guide(package: dict):
    if not isinstance(package, dict) or set(package) != TOP_KEYS:
        raise ValueError("须知顶层字段不完整")
    if package["exam"] != "河南省考" or package["edition"] != "2026" or package["title"] != "考公小白须知":
        raise ValueError("须知考试、年度或标题不符合契约")
    if package["official_home"] != "http://www.hnrsks.com" or package["reference_after"] != "2026-03-15":
        raise ValueError("官方网站或流程日期界限不符合契约")
    if "不是报名依据" not in package["disclaimer"]:
        raise ValueError("免责声明缺少报名依据说明")
    date.fromisoformat(package["reference_after"])
    sections = package["sections"]
    facts = package["facts"]
    if not isinstance(sections, list) or [item.get("id") if isinstance(item, dict) else None for item in sections] != list(SECTION_IDS):
        raise ValueError("小节顺序不符合契约")
    if not isinstance(facts, list):
        raise ValueError("事实表必须是数组")
    fact_ids = []
    for fact in facts:
        if not isinstance(fact, dict) or set(fact) != FACT_KEYS:
            raise ValueError("事实字段不完整")
        _text_list([fact["id"], fact["text"], fact["source_label"], fact["source_url"], fact["published_on"]], "事实")
        if not fact["source_url"].startswith(("http://", "https://")):
            raise ValueError("事实来源必须是网页地址")
        date.fromisoformat(fact["published_on"])
        fact_ids.append(fact["id"])
    if len(fact_ids) != len(set(fact_ids)) or set(fact_ids) != set(REQUIRED_FACT_IDS):
        raise ValueError("事实标识重复或与清单不一致")
    referenced = []
    for section in sections:
        if set(section) != SECTION_KEYS or not str(section["title"]).strip():
            raise ValueError("小节字段不完整")
        _text_list(section["paragraphs"], "段落")
        _text_list(section["bullets"], "清单")
        referenced.extend(_id_list(section["fact_ids"], "小节事实"))
        steps = section["steps"]
        if not isinstance(steps, list):
            raise ValueError("步骤必须是数组")
        if not section["paragraphs"] and not section["bullets"] and not steps:
            raise ValueError("小节缺少正文")
        for step in steps:
            if not isinstance(step, dict) or set(step) != STEP_KEYS or not step["title"].strip() or not step["text"].strip():
                raise ValueError("步骤字段不完整")
            referenced.extend(_id_list(step["fact_ids"], "步骤事实"))
    if any(item not in fact_ids for item in referenced) or set(referenced) != set(fact_ids):
        raise ValueError("事实引用不存在或存在未被引用的事实")
    blob = "\n".join(_strings(package))
    if any(phrase in blob for phrase in BANNED):
        raise ValueError("须知包含超出本页定位的表述")
    choose = next(section for section in sections if section["id"] == "choose-position")
    choose_blob = "\n".join(_strings({key: choose[key] for key in ("paragraphs", "bullets", "steps")}))
    if any(phrase not in choose_blob for phrase in CHOOSE_PHRASES):
        raise ValueError("选岗小节缺少定位语句")
    eligibility = next(section for section in sections if section["id"] == "eligibility")
    if ELIGIBILITY_SENTENCE not in "\n".join(_strings(eligibility)):
        raise ValueError("资格小节缺少对照说明")


def _approved(release: dict, sha256: str) -> bool:
    if not isinstance(release, dict) or release.get("sha256") != sha256 or release.get("human_reviewed") is not True:
        return False
    reviewer = release.get("reviewer")
    reviewed_at = release.get("reviewed_at")
    if not isinstance(reviewer, str) or not reviewer.strip() or not isinstance(reviewed_at, str):
        return False
    try:
        parsed = datetime.fromisoformat(reviewed_at)
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _public(package: dict, today: date, available: bool) -> dict:
    status = "past" if today > date.fromisoformat(package["reference_after"]) else "current"
    return {
        "exam": package["exam"], "edition": package["edition"], "title": package["title"],
        "official_home": package["official_home"], "disclaimer": package["disclaimer"],
        "available": available, "notice": "" if available else UNPUBLISHED_NOTICE,
        "cycle_status": status, "cycle_note": PAST_NOTE if status == "past" else CURRENT_NOTE,
        "sections": package["sections"] if available else [],
        "facts": package["facts"] if available else [],
    }


class ExamGuide:
    def __init__(self, directory: Path = GUIDE_DIR):
        self.directory = directory

    def load_package(self) -> dict:
        path = self.directory / "guide.json"
        if not path.is_file():
            raise GuideUnavailable("missing")
        try:
            package = json.loads(path.read_text(encoding="utf-8"))
        except OSError:
            raise GuideUnavailable("unreadable") from None
        except json.JSONDecodeError:
            raise GuideUnavailable("invalid-json") from None
        try:
            validate_guide(package)
        except (ValueError, KeyError, TypeError):
            raise GuideUnavailable("invalid-structure") from None
        return package

    def public_guide(self, today: date | None = None) -> dict:
        package = self.load_package()
        as_of = today or shanghai_today()
        release_path = self.directory / "release.json"
        if not release_path.is_file():
            return _public(package, as_of, False)
        try:
            release = json.loads(release_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return _public(package, as_of, False)
        return _public(package, as_of, _approved(release, digest(package)))


exam_guide = ExamGuide()
