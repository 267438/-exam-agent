"""
自定义课程隔离 / 草稿锁 / 检索不串课回归测试。

在**临时空库**上运行，绝不触碰 backend/exam_agent.db。

覆盖（计划任务 16）：
    1. A 建课并确认，写入仅 A 可见的资料
    2. B 建课并确认，写入仅 B 可见的资料
    3. 非属主按 id 取课程 → None / 404
    4. 非属主删除课程 → False / 404
    5. B 课检索「Java」不含 A 的关键字
    6. A 课检索「Python」不含 B 的关键字
    7. 自定义检索器源码不引用 AiLearningChunk（不串平台课）
    8. 已确认课 regenerate-outline / confirm → 409
    9. A 的 prepare_ask knowledge_block 不含 B 资料原文

运行：
    cd backend && python tests/test_custom_course_isolation.py
"""

from __future__ import annotations

import inspect
import os
import sys
import tempfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

_TMP = tempfile.mkdtemp(prefix="custom_course_iso_")
_DB = os.path.join(_TMP, "t.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "custom-course-test-secret")

from app.core.database import Base, SessionLocal, engine  # noqa: E402
import app.models  # noqa: E402,F401
from app.models.user import User  # noqa: E402
from app.repositories.custom_course_repository import CustomCourseRepository  # noqa: E402
from app.schemas.custom_course_schema import CourseCreateRequest, MaterialIn  # noqa: E402
from app.services import custom_course_llm  # noqa: E402
from app.services import custom_course_retriever as retriever_module  # noqa: E402
from app.services.custom_course_errors import CustomCourseError  # noqa: E402
from app.services.custom_course_service import custom_course_service  # noqa: E402
from app.services.security import hash_password  # noqa: E402

USER_A = "cca"
USER_B = "ccb"
# 两门课的资料都含「Java」，用于证明检索按 (user, course) 分桶而非按关键词串课
TOKEN_A = "ZZZONLYA"
TOKEN_B = "ZZZONLYB"

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    print(f"{'PASS' if condition else 'FAIL'} | {name}{('  ' + detail) if detail and not condition else ''}")
    if not condition:
        FAILURES.append(name)


def outline_payload() -> dict:
    return {
        "title": "隔离测试课",
        "total_days": 3,
        "days": [
            {"day": i, "title": f"Day {i}", "objectives": [f"目标 {i}"], "estimated_minutes": 45}
            for i in range(1, 4)
        ],
        "assumptions": ["内容由模型生成，可能有错"],
        "follow_up_question": "",
    }


def fake_complete_json(system_prompt, user_prompt, temperature=0.3, retries=1):
    return outline_payload()


def main() -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        for uid in (USER_A, USER_B):
            db.add(
                User(
                    id=uid,
                    display_name=uid,
                    password_hash=hash_password("Test12345"),
                    is_active=True,
                )
            )
        db.commit()

        custom_course_llm.complete_json = fake_complete_json  # type: ignore[assignment]

        # 1. A 建课并确认（带资料）
        ca = custom_course_service.create_course(
            db,
            USER_A,
            CourseCreateRequest(
                topic="Java 主题",
                materials=[MaterialIn(name="a.md", text=f"A 独有 Java 资料 {TOKEN_A}")],
            ),
        )
        custom_course_service.confirm(db, USER_A, ca.id)

        # 2. B 建课并确认（带资料）
        cb = custom_course_service.create_course(
            db,
            USER_B,
            CourseCreateRequest(
                topic="Python 主题",
                materials=[MaterialIn(name="b.md", text=f"B 独有 Java 资料 {TOKEN_B}")],
            ),
        )
        custom_course_service.confirm(db, USER_B, cb.id)

        repo = CustomCourseRepository(db)

        # 3. 非属主按 id 取课程 → None / 404
        check("repo.get_course 跨用户为 None", repo.get_course(USER_A, cb.id) is None)
        try:
            custom_course_service.get_detail(db, USER_A, cb.id)
            check("service.get_detail 跨用户 404", False)
        except CustomCourseError as e:
            check("service.get_detail 跨用户 404", e.status_code == 404, str(e.status_code))

        # 4. 非属主删除 → False / 404
        check("repo.delete_course 跨用户 False", repo.delete_course(USER_A, cb.id) is False)
        try:
            custom_course_service.delete_course(db, USER_A, cb.id)
            check("service.delete_course 跨用户 404", False)
        except CustomCourseError as e:
            check("service.delete_course 跨用户 404", e.status_code == 404, str(e.status_code))

        # 5. B 课检索 Java：应命中 B 自己的资料，绝不含 A 的关键字
        hits_b = retriever_module.custom_course_retriever.search(db, "Java", USER_B, cb.id)
        check(
            "B 课检索命中自己资料",
            any(TOKEN_B in h["content"] for h in hits_b),
            str([h["title"] for h in hits_b]),
        )
        check(
            "B 课检索不含 A 资料",
            all(TOKEN_A not in h["content"] for h in hits_b),
            str([h["title"] for h in hits_b]),
        )

        # 6. A 课检索「关键字/Java」不含 B 关键字
        hits_a = retriever_module.custom_course_retriever.search(db, "Java", USER_A, ca.id)
        check(
            "A 课检索不含 B 资料",
            all(TOKEN_B not in h["content"] for h in hits_a),
            str([h["title"] for h in hits_a]),
        )
        # A 课能检索到自己的资料
        check("A 课检索能命中自己资料", any(TOKEN_A in h["content"] for h in hits_a))

        # 7. 自定义检索器不引用 AiLearningChunk
        src = inspect.getsource(retriever_module)
        check("检索器源码不出现 AiLearningChunk", "AiLearningChunk" not in src)

        # 8. 已确认课 regenerate / confirm → 409
        try:
            custom_course_service.regenerate_outline(db, USER_A, ca.id)
            check("active 重生成大纲 409", False)
        except CustomCourseError as e:
            check("active 重生成大纲 409", e.status_code == 409, str(e.status_code))
        try:
            custom_course_service.confirm(db, USER_A, ca.id)
            check("active 再确认 409", False)
        except CustomCourseError as e:
            check("active 再确认 409", e.status_code == 409, str(e.status_code))

        # 9. A 的 prepare_ask 不含 B 资料原文
        ctx = custom_course_service.prepare_ask(db, USER_A, ca.id, "Java 资料")
        check("A 问答不含 B 资料", TOKEN_B not in ctx["knowledge_block"])
        check("A 问答来源为 dict", all(isinstance(s, dict) for s in ctx["sources"]))
    finally:
        db.close()

    print()
    if FAILURES:
        print(f"❌ {len(FAILURES)} 项失败: {FAILURES}")
        return 1
    print("[OK] 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
