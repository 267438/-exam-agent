"""自定义课程服务：生成 / 当前课 / 两关 / 翻页。

**不调真实模型**（``llm_service.chat_completion`` 被替换成队列桩），
数据库指向临时目录，绝不碰开发库 ``exam_agent.db``、也不碰 ``docs/ai-learning/``。

可独立运行::

    cd backend && python tests/test_custom_learning_service.py
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

# 必须在导入 app 之前改掉数据库地址、垫假 key、关掉 SQL echo：
# 1) 避免污染开发库；2) 避免 OpenAI() 因缺 key 在导入期抛异常；3) 避免输出被 SQL 淹没
_TMP_DIR = Path(tempfile.mkdtemp(prefix="exam-agent-custom-learning-"))
os.environ.setdefault("LLM_API_KEY", "test-key")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DIR.as_posix()}/test.db"
os.environ["APP_ENV"] = "production"

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.database import SessionLocal, create_tables  # noqa: E402
from app.prompts.custom_curriculum_prompt import (  # noqa: E402
    CURRICULUM_OUTLINE_PROMPT,
    DAY_LESSON_PROMPT,
)
from app.schemas.custom_learning_schema import CustomGenerateRequest  # noqa: E402
from app.services import custom_curriculum_service as ccs  # noqa: E402
from app.services.llm_service import LLMError, llm_service  # noqa: E402

create_tables()

# --------------------------------------------------------------------------- #
# LLM 桩：按队列吐固定输出，并记录每次调用
# --------------------------------------------------------------------------- #
_original_chat_completion = llm_service.chat_completion
CALLS: list[dict] = []
QUEUE: list[str] = []


def _fake_chat_completion(messages, stream=False, temperature=None, module=None):
    CALLS.append({"module": module, "messages": messages, "temperature": temperature})
    if not QUEUE:
        raise AssertionError("测试桩没有更多预设输出了，检查 QUEUE 是否给够")
    return QUEUE.pop(0)


def _use_stub() -> None:
    """启用桩并清空调用记录（每个用例从零开始计数）。"""
    llm_service.chat_completion = _fake_chat_completion
    CALLS.clear()
    QUEUE.clear()


def _restore() -> None:
    llm_service.chat_completion = _original_chat_completion
    QUEUE.clear()


def _outline_json(total_days: int = 3, quiz_per_day: int = 3, title: str = "Java 零基础入门") -> str:
    """造一份合法大纲 JSON。"""
    days = []
    for day in range(1, total_days + 1):
        days.append(
            {
                "day": day,
                "title": f"第 {day} 天",
                "objectives": [f"目标 {day}A", f"目标 {day}B"],
                "focus": f"重点 {day}",
                "gate": f"Day {day} 掌握标准",
                "quiz": [
                    {"q": f"Day{day} 题 {i}", "hint": f"提示 {i}"}
                    for i in range(1, quiz_per_day + 1)
                ],
                "practice": f"Day {day} 动手练习",
            }
        )
    return json.dumps(
        {"title": title, "topic": "Java", "total_days": total_days, "days": days},
        ensure_ascii=False,
    )


def _lesson_md(day: int = 1) -> str:
    """造一段课文 Markdown。"""
    return (
        f"# Day {day} · 第 {day} 天\n\n"
        "## 今日目标\n- 目标 A\n\n"
        "## 核心讲解\n正文内容\n\n"
        "## 动手练习\n练习内容\n\n"
        "## 概念小测（3 题）\n1. 题一\n2. 题二\n3. 题三\n\n"
        "## 掌握标准\n- 达标\n"
    )


_uid_seq = 0


def _uid() -> str:
    """每个用例用一个独立 user_id，避免用例之间互相干扰。"""
    global _uid_seq
    _uid_seq += 1
    return f"u{_uid_seq}"


def _request(user_id: str, total_days: int = 3, topic: str = "Java") -> CustomGenerateRequest:
    return CustomGenerateRequest(topic=topic, total_days=total_days, level="零基础", user_id=user_id)


def _count(table: str) -> int:
    conn = sqlite3.connect(_TMP_DIR / "test.db")
    try:
        return conn.execute(f"select count(*) from {table}").fetchone()[0]
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# 1. 生成
# --------------------------------------------------------------------------- #
def test_generate_creates_curriculum_with_day_one_lesson() -> None:
    _use_stub()
    uid = _uid()
    QUEUE.extend([_outline_json(3), _lesson_md(1)])
    try:
        with SessionLocal() as db:
            payload = ccs.generate(db, _request(uid, total_days=3))

        assert payload["topic"] == "Java"
        assert payload["total_days"] == 3
        assert payload["current_day"] == 1
        assert payload["status"] == "in_progress"
        assert payload["quiz_submitted"] is False
        assert payload["practice_submitted"] is False
        assert payload["lesson"]["day"] == 1
        assert payload["lesson"]["exists"] is True
        assert payload["lesson"]["created"] is True
        assert payload["lesson"]["path"] == f"custom://{payload['curriculum_id']}/day/1"
        assert "# Day 1" in payload["lesson"]["content"]

        # 恰好两次调用：大纲 + Day 1 课文，且都走「自定义课程」模块
        assert len(CALLS) == 2, f"应只调 2 次模型，实际 {len(CALLS)} 次"
        assert {c["module"] for c in CALLS} == {ccs.MODULE_NAME}
        assert CURRICULUM_OUTLINE_PROMPT in CALLS[0]["messages"][0]["content"]
        assert DAY_LESSON_PROMPT in CALLS[1]["messages"][0]["content"]

        # 落库证据：3 天大纲 + 激活标记
        with SessionLocal() as db:
            days = ccs.CustomCurriculumRepository(db).list_days(payload["curriculum_id"])
        assert [d.day for d in days] == [1, 2, 3]
        assert len(days[0].quiz) == 3
        assert days[0].objectives == ["目标 1A", "目标 1B"]
        assert days[1].lesson_markdown == ""
    finally:
        _restore()


def test_generate_accepts_fenced_json() -> None:
    _use_stub()
    uid = _uid()
    QUEUE.extend(["```json\n" + _outline_json(3) + "\n```", _lesson_md(1)])
    try:
        with SessionLocal() as db:
            payload = ccs.generate(db, _request(uid, total_days=3))
        assert payload["total_days"] == 3
        assert payload["lesson"]["exists"] is True
    finally:
        _restore()


def test_generate_retries_once_on_invalid_outline() -> None:
    """第一次少一道题 → 触发一次修复重试 → 第二次成功。"""
    _use_stub()
    uid = _uid()
    bad = _outline_json(3, quiz_per_day=1)
    QUEUE.extend([bad, _outline_json(3), _lesson_md(1)])
    try:
        with SessionLocal() as db:
            payload = ccs.generate(db, _request(uid, total_days=3))
        assert payload["current_day"] == 1
        assert len(CALLS) == 3, "应为：大纲 → 修复重试 → Day1 课文"
        repair = CALLS[1]["messages"][1]["content"]
        assert "上次输出无法解析" in repair, "重试消息应带上修正要求"
        assert "小测不足" in repair, "重试消息应带上校验错误"
    finally:
        _restore()


def test_generate_raises_after_two_invalid_outlines_and_writes_nothing() -> None:
    _use_stub()
    uid = _uid()
    before = _count("custom_curricula")
    QUEUE.extend([_outline_json(3, quiz_per_day=1), "完全不是 JSON 的一段话"])
    try:
        with SessionLocal() as db:
            try:
                ccs.generate(db, _request(uid, total_days=3))
            except LLMError as exc:
                assert exc.public_message == "课程生成结果无法解析，请重试"
            else:
                raise AssertionError("两次非法输出应抛 LLMError")
        assert len(CALLS) == 2, "只允许「一击 + 一次重试」"
        assert _count("custom_curricula") == before, "解析失败不得落库"
    finally:
        _restore()


def test_generate_rejects_blank_topic_without_calling_model() -> None:
    """空白科目必须在调模型之前就拒绝。"""
    _use_stub()
    uid = _uid()
    try:
        try:
            _request(uid, topic="   ")
        except Exception as exc:  # pydantic ValidationError
            assert "科目不能为空" in str(exc)
        else:
            raise AssertionError("schema 层应拒绝空白科目")

        # 再绕过 schema 校验走 service，确认连模型都不调
        raw = CustomGenerateRequest.model_construct(
            topic="   ", total_days=3, level="零基础", daily_hours=0, user_request="", user_id=uid
        )
        with SessionLocal() as db:
            try:
                ccs.generate(db, raw)
            except ValueError as exc:
                assert "科目不能为空" in str(exc)
            else:
                raise AssertionError("service 层应拒绝空白科目")
        assert CALLS == [], "空白科目不应触发任何模型调用"
    finally:
        _restore()


# --------------------------------------------------------------------------- #
# 2. 当前课 / 两关 / 翻页
# --------------------------------------------------------------------------- #
def test_get_current_without_curriculum_raises_not_found() -> None:
    with SessionLocal() as db:
        try:
            ccs.get_current(db, _uid())
        except ccs.CurriculumNotFound:
            pass
        else:
            raise AssertionError("无课程应抛 CurriculumNotFound")


def test_advance_blocked_without_gates_keeps_current_day() -> None:
    _use_stub()
    uid = _uid()
    QUEUE.extend([_outline_json(3), _lesson_md(1)])
    try:
        with SessionLocal() as db:
            ccs.generate(db, _request(uid, total_days=3))
        with SessionLocal() as db:
            try:
                ccs.advance_if_ready(db, uid)
            except ccs.GateNotPassed as exc:
                assert exc.current_day == 1
                assert len(exc.missing) == 2
                assert any("小测" in m for m in exc.missing)
                assert any("练习" in m for m in exc.missing)
            else:
                raise AssertionError("两关未过应抛 GateNotPassed")
        with SessionLocal() as db:
            current = ccs.get_current(db, uid)
        assert current["current_day"] == 1, "未达标不得改 current_day"
        assert current["lesson"]["day"] == 1
    finally:
        _restore()


def test_advance_after_both_gates_moves_to_day_two() -> None:
    _use_stub()
    uid = _uid()
    QUEUE.extend([_outline_json(3), _lesson_md(1)])
    try:
        with SessionLocal() as db:
            ccs.generate(db, _request(uid, total_days=3))

        with SessionLocal() as db:
            payload = ccs.submit_quiz(db, uid, "1. A\n2. B\n3. C")
            assert payload["quiz_submitted"] is True
            assert payload["practice_submitted"] is False
            assert payload["current_day"] == 1

        with SessionLocal() as db:
            try:
                ccs.advance_if_ready(db, uid)
            except ccs.GateNotPassed as exc:
                assert any("练习" in m for m in exc.missing)
            else:
                raise AssertionError("只交小测不应能翻页")

        with SessionLocal() as db:
            payload = ccs.submit_practice(db, uid, "我写了一个 HelloWorld 并跑通了。")
            assert payload["practice_submitted"] is True

        QUEUE.append(_lesson_md(2))  # 翻页时懒生成 Day 2 课文
        with SessionLocal() as db:
            payload = ccs.advance_if_ready(db, uid)

        assert payload["advanced"] is True
        assert payload["current_day"] == 2
        assert payload["status"] == "in_progress"
        assert payload["completed_days"] == [1]
        assert payload["quiz_submitted"] is False, "翻页后新一天两关应归零"
        assert payload["practice_submitted"] is False
        assert payload["lesson"]["day"] == 2
        assert payload["lesson"]["created"] is True
        assert "# Day 2" in payload["lesson"]["content"]

        with SessionLocal() as db:
            again = ccs.get_current(db, uid)
        assert again["current_day"] == 2
        assert again["lesson"]["day"] == 2
    finally:
        _restore()


def test_completed_after_last_day_and_no_more_advance() -> None:
    _use_stub()
    uid = _uid()
    QUEUE.extend([_outline_json(3), _lesson_md(1)])
    try:
        with SessionLocal() as db:
            ccs.generate(db, _request(uid, total_days=3))

        for day in (1, 2, 3):
            QUEUE.append(_lesson_md(day + 1))
            with SessionLocal() as db:
                ccs.submit_quiz(db, uid, "1. A\n2. B\n3. C")
            with SessionLocal() as db:
                ccs.submit_practice(db, uid, "练习正文足够长，可以过关。")
            with SessionLocal() as db:
                payload = ccs.advance_if_ready(db, uid)

        assert payload["current_day"] == 4
        assert payload["status"] == "completed"
        assert payload["completed_days"] == [1, 2, 3]
        assert payload["lesson"] is None, "完成的课程不再要求课文"

        with SessionLocal() as db:
            done = ccs.get_current(db, uid)
        assert done["status"] == "completed"
        assert done["lesson"] is None

        with SessionLocal() as db:
            try:
                ccs.advance_if_ready(db, uid)
            except ccs.ProgressError as exc:
                assert "已完成" in str(exc)
            else:
                raise AssertionError("已完成课程不应能继续翻页")

        with SessionLocal() as db:
            try:
                ccs.submit_quiz(db, uid, "1. A\n2. B\n3. C")
            except ccs.ProgressError as exc:
                assert "已完成" in str(exc)
            else:
                raise AssertionError("已完成课程不应能提交小测")
    finally:
        _restore()


def test_submit_quiz_rejects_fewer_than_three_answers() -> None:
    _use_stub()
    uid = _uid()
    QUEUE.extend([_outline_json(3), _lesson_md(1)])
    try:
        with SessionLocal() as db:
            ccs.generate(db, _request(uid, total_days=3))
        with SessionLocal() as db:
            try:
                ccs.submit_quiz(db, uid, "只有一句话")
            except ccs.ProgressError as exc:
                assert "至少作答 3 题" in str(exc)
            else:
                raise AssertionError("不足 3 题应被拒绝")
        with SessionLocal() as db:
            assert ccs.get_current(db, uid)["quiz_submitted"] is False
    finally:
        _restore()


def test_submit_practice_rejects_short_content() -> None:
    _use_stub()
    uid = _uid()
    QUEUE.extend([_outline_json(3), _lesson_md(1)])
    try:
        with SessionLocal() as db:
            ccs.generate(db, _request(uid, total_days=3))
        with SessionLocal() as db:
            try:
                ccs.submit_practice(db, uid, "过了")
            except ccs.ProgressError as exc:
                assert "太短" in str(exc)
            else:
                raise AssertionError("过短的练习应被拒绝")
    finally:
        _restore()


# --------------------------------------------------------------------------- #
# 3. 列表 / 切换 / 聊天指针
# --------------------------------------------------------------------------- #
def test_activate_switches_current_curriculum() -> None:
    _use_stub()
    uid = _uid()
    QUEUE.extend([_outline_json(3, title="Java 课"), _lesson_md(1)])
    QUEUE.extend([_outline_json(3, title="Python 课"), _lesson_md(1)])
    try:
        with SessionLocal() as db:
            first = ccs.generate(db, _request(uid, topic="Java"))
        with SessionLocal() as db:
            second = ccs.generate(db, _request(uid, topic="Python"))
        assert second["title"] == "Python 课"

        with SessionLocal() as db:
            rows = ccs.list_curricula(db, uid)
        assert len(rows) == 2
        assert sum(1 for r in rows if r["is_active"]) == 1, "同一用户只能有一份激活课程"
        assert rows[0]["title"] == "Python 课", "最新生成的在最前"

        with SessionLocal() as db:
            summary = ccs.activate(db, uid, first["curriculum_id"])
        assert summary["is_active"] is True
        with SessionLocal() as db:
            current = ccs.get_current(db, uid)
        assert current["curriculum_id"] == first["curriculum_id"]
        assert current["topic"] == "Java"

        with SessionLocal() as db:
            try:
                ccs.activate(db, uid, 999999)
            except ccs.CurriculumNotFound:
                pass
            else:
                raise AssertionError("不存在的课程应抛 CurriculumNotFound")
    finally:
        _restore()


def test_custom_day_note_reflects_state() -> None:
    _use_stub()
    uid = _uid()
    with SessionLocal() as db:
        assert ccs.custom_day_note(db, uid) is None, "无课程时不应注入指针"

    QUEUE.extend([_outline_json(3, title="Java 课"), _lesson_md(1)])
    try:
        with SessionLocal() as db:
            ccs.generate(db, _request(uid, total_days=3))
        with SessionLocal() as db:
            note = ccs.custom_day_note(db, uid)
        assert note is not None
        assert "【当前自定义课程】" in note
        assert "Day 1" in note
        assert "Java 课" in note

        with SessionLocal() as db:
            ccs.submit_quiz(db, uid, "1. A\n2. B\n3. C")
        with SessionLocal() as db:
            ccs.submit_practice(db, uid, "练习正文足够长，可以过关。")
        QUEUE.append(_lesson_md(2))  # 翻页时懒生成 Day 2 课文
        with SessionLocal() as db:
            ccs.advance_if_ready(db, uid)
        with SessionLocal() as db:
            assert "Day 2" in (ccs.custom_day_note(db, uid) or "")
    finally:
        _restore()


def test_custom_day_note_safe_without_session() -> None:
    assert ccs.custom_day_note(None, "anyone") is None


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed: list[str] = []
    for func in tests:
        try:
            func()
        except AssertionError as exc:
            failed.append(f"{func.__name__}: {exc}")
            print(f"FAIL {func.__name__}: {exc}")
        else:
            print(f"PASS {func.__name__}")
    print(f"\n{len(tests) - len(failed)}/{len(tests)} 通过（临时库：{_TMP_DIR}）")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
