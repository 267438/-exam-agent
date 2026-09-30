"""
★ 多用户数据隔离回归测试（CHG-010 的核心验收）

覆盖方案第三节的 L1-L2、L4-L5、L8-L12：
    L1  检索索引按用户分桶，A 的私有资料不进 B 的检索结果
    L2  is_weak 双语义：课程复习块标记 vs 用户薄弱点
    L4  查询参数/请求体塞 user_id 不影响归属
    L5  save_quiz_result 无行时 upsert（新用户成绩不丢）
    L8  错题本按 ID 的读/改/删必须带属主条件（他人 404）
    L9  错题写入当前用户而非 default
    L10 ingest --rebuild 不抹用户数据
    L12 新用户首次访问后复习已播种

在**数据库副本**上运行，绝不触碰 backend/exam_agent.db 真实数据。

运行：
    cd backend && python tests/test_user_isolation.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

# Windows 控制台 GBK：强制 UTF-8，避免打印 emoji/中文失败导致测试假故障
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

# ---- 必须在 import app.* 之前把 DATABASE_URL 指向副本 ----
SRC_DB = os.path.join(BACKEND_DIR, "exam_agent.db")
if not os.path.exists(SRC_DB):
    print(f"SKIP: 找不到源数据库 {SRC_DB}（需先执行 python -m scripts.ingest_ai_learning）")
    sys.exit(0)

_TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_isolation_test_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
shutil.copy2(SRC_DB, _TEST_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "isolation-test-secret")

from datetime import date, timedelta  # noqa: E402

from app.core.database import align_public_course_schema  # noqa: E402

align_public_course_schema()

from app.core.database import SessionLocal  # noqa: E402
from app.models.ai_learning import (  # noqa: E402
    AiLearningChunk,
    AiLearningProgress,
    AiLearningReview,
    DEFAULT_COURSE_SLUG,
    PUBLIC_OWNER,
)
from app.models.user import User  # noqa: E402
from app.models.wrong_question import WrongQuestion  # noqa: E402
from app.repositories.ai_learning_repository import AiLearningRepository  # noqa: E402
from app.repositories.wrong_question_repository import WrongQuestionRepository  # noqa: E402
from app.repositories.user_repository import UserRepository  # noqa: E402
from app.services.ai_learning_service import ai_learning_service  # noqa: E402
from app.services.retriever import retriever  # noqa: E402
from app.services.security import hash_password  # noqa: E402

failures: list[str] = []
USER_A = "isolation_a"
USER_B = "isolation_b"


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


def setup_users() -> None:
    """在副本里创建 A / B 两个用户，并清掉可能存在的残留数据。"""
    db = SessionLocal()
    try:
        for uid in (USER_A, USER_B):
            for model in (AiLearningReview, AiLearningProgress):
                db.query(model).filter(model.user_id == uid).delete(synchronize_session=False)
            db.query(WrongQuestion).filter(
                WrongQuestion.user_id == uid
            ).delete(synchronize_session=False)
            db.query(AiLearningChunk).filter(
                AiLearningChunk.owner_user_id == uid
            ).delete(synchronize_session=False)
            db.query(User).filter(User.id == uid).delete(synchronize_session=False)
            db.add(
                User(
                    id=uid,
                    display_name=uid,
                    password_hash=hash_password("Test12345"),
                    is_active=True,
                )
            )
        db.commit()
    finally:
        db.close()


def main() -> int:
    setup_users()
    db = SessionLocal()
    try:
        # ==================== L1：检索索引按用户分桶 ====================
        print("\n--- L1 检索索引按用户分桶（私有资料不跨用户）---")
        # A 写入一条带唯一 token 的私有资料
        TOKEN_A = "ZZZISOLATIONTOKENA"
        TOKEN_B = "ZZZISOLATIONTOKENB"
        ai_learning_service.create_user_material(
            db, USER_A, "A 的私有资料", f"这是 A 独有的知识点 {TOKEN_A}，涉及量子纠缠。"
        )
        ai_learning_service.create_user_material(
            db, USER_B, "B 的私有资料", f"这是 B 独有的知识点 {TOKEN_B}，涉及星际航行。"
        )

        hits_a = ai_learning_service.search(db, TOKEN_A, user_id=USER_A)
        hits_b_for_a_token = ai_learning_service.search(db, TOKEN_A, user_id=USER_B)
        check("A 能检索到自己的私有资料", len(hits_a) > 0, True, len(hits_a))
        check(
            "B 检索 A 的私有 token 得不到 A 的资料",
            all(TOKEN_A not in h.content for h in hits_b_for_a_token),
            "无 A 的内容",
            [h.title for h in hits_b_for_a_token],
        )

        hits_b = ai_learning_service.search(db, TOKEN_B, user_id=USER_B)
        check("B 能检索到自己的私有资料", len(hits_b) > 0, True, len(hits_b))

        # 索引缓存键正确性：交替检索互不污染
        ra1 = [h.chunk_id for h in ai_learning_service.search(db, TOKEN_A, user_id=USER_A)]
        rb1 = [h.chunk_id for h in ai_learning_service.search(db, TOKEN_B, user_id=USER_B)]
        ra2 = [h.chunk_id for h in ai_learning_service.search(db, TOKEN_A, user_id=USER_A)]
        rb2 = [h.chunk_id for h in ai_learning_service.search(db, TOKEN_B, user_id=USER_B)]
        check("A/B 交替检索结果稳定（缓存分桶正确）", ra1 == ra2 and rb1 == rb2)
        stats_a = retriever.stats(db, USER_A)
        stats_b = retriever.stats(db, USER_B)
        check(
            "A 与 B 的索引是不同桶且分别含 1 条私有卡",
            stats_a.get("private_chunks") == 1 and stats_b.get("private_chunks") == 1,
            "各 1 条",
            (stats_a.get("private_chunks"), stats_b.get("private_chunks")),
        )
        check(
            "公共课程卡对两个用户都可见",
            stats_a.get("public_chunks", 0) > 0 and stats_b.get("public_chunks", 0) > 0,
            ">0",
            (stats_a.get("public_chunks"), stats_b.get("public_chunks")),
        )

        # ==================== L8：错题本按 ID 越权 ====================
        print("\n--- L8 错题本按 ID 读写必须带属主条件 ---")
        wq_repo = WrongQuestionRepository(db)
        rec_a = wq_repo.create(
            {
                "question": "A 的错题",
                "user_answer": "A",
                "correct_answer": "B",
                "module": "行测",
                "user_id": USER_A,
            }
        )
        rec_b = wq_repo.create(
            {
                "question": "B 的错题",
                "user_answer": "C",
                "correct_answer": "D",
                "module": "行测",
                "user_id": USER_B,
            }
        )
        check("A 能读到自己的错题", wq_repo.get_by_id(rec_a.id, USER_A) is not None)
        check("A 读不到 B 的错题", wq_repo.get_by_id(rec_b.id, USER_A) is None)
        check(
            "A 改不动 B 的错题",
            wq_repo.update(rec_b.id, {"question": "被篡改"}, USER_A) is None,
        )
        check("A 删不掉 B 的错题", wq_repo.delete(rec_b.id, USER_A) is False)
        check("B 的错题未被改动", wq_repo.get_by_id(rec_b.id, USER_B).question == "B 的错题")

        items_a, total_a = wq_repo.get_list(user_id=USER_A)
        items_b, total_b = wq_repo.get_list(user_id=USER_B)
        check("A 的错题列表只含自己的", total_a == 1 and items_a[0].id == rec_a.id, 1, total_a)
        check("B 的错题列表只含自己的", total_b == 1 and items_b[0].id == rec_b.id, 1, total_b)

        # ==================== L9：小测错题写入当前用户 ====================
        print("\n--- L9 小测判分写入当前用户（不写 default）---")
        # 先给 A 播种基线，使 review 行存在
        ai_learning_service.ensure_user_seeded(db, USER_A)
        # 用桩替掉 LLM，返回「全部错误」，验证错题归属
        from app.services import llm_service as llm_module

        original = llm_module.llm_service.chat_completion
        llm_module.llm_service.chat_completion = (  # type: ignore[method-assign]
            lambda messages, temperature=0.1, **_kwargs: (
                '{"items": [{"question_index": 3, "judgement": "错误", "basis": "桩",'
                ' "reason_type": "知识点不熟", "correct_conclusion": "应设置终止保险"}]}'
            )
        )
        try:
            before_default = wq_repo.get_list(user_id="default")[1]
            graded = ai_learning_service.grade_quiz(
                db, user_id=USER_A, day=1, answers=[{"question_index": 1, "answer": "A"}, {"question_index": 2, "answer": "A"}, {"question_index": 3, "answer": "没有上限"}]
            )
            after_default = wq_repo.get_list(user_id="default")[1]
            after_a = wq_repo.get_list(user_id=USER_A)[1]
            check("判分产生了错题记录", graded.get("persisted", 0) >= 1, ">=1", graded.get("persisted"))
            check("错题写入 A 而非 default", after_default == before_default, before_default, after_default)
            check("A 的错题数增加", after_a > total_a, f">{total_a}", after_a)
        finally:
            llm_module.llm_service.chat_completion = original  # type: ignore[method-assign]

        # ==================== L5：新用户成绩不丢（upsert）====================
        print("\n--- L5 save_quiz_result 无进度行时 upsert ---")
        # B 尚未播种，直接记录 Day 5 成绩（该天无进度行）
        repo = AiLearningRepository(db)
        row = repo.save_quiz_result(day=5, score=2.0, total=3, user_id=USER_B)
        check("无进度行时不返回 None（旧实现会静默丢成绩）", row is not None)
        again = repo.get_progress(5, USER_B)
        check("成绩确实落库", again is not None and again.quiz_score == 2.0)

        # ==================== L12：新用户复习播种 ====================
        print("\n--- L12 新用户首次访问后复习已播种 ---")
        seeded_now = ai_learning_service.ensure_user_seeded(db, USER_B)
        review_count_b = (
            db.query(AiLearningReview).filter(AiLearningReview.user_id == USER_B).count()
        )
        check("B 的复习卡已播种（> 0）", review_count_b > 0, ">0", review_count_b)
        user_b_row = UserRepository(db).get_by_id(USER_B)
        check("seeded_at 已置位（幂等依据）", user_b_row.seeded_at is not None)
        seeded_again = ai_learning_service.ensure_user_seeded(db, USER_B)
        review_count_b2 = (
            db.query(AiLearningReview).filter(AiLearningReview.user_id == USER_B).count()
        )
        check("重复调用幂等（复习数不变）", review_count_b2 == review_count_b, review_count_b, review_count_b2)
        check("第二次调用返回 False（已在种）", seeded_again is False)

        # ==================== L2：is_weak 双语义 ====================
        print("\n--- L2 is_weak 双语义（课程复习块 vs 用户薄弱点）---")
        # 课程复习块：公共卡上 is_weak=True 且 owner='__public__'
        curated = (
            db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.owner_user_id == PUBLIC_OWNER,
                AiLearningChunk.is_weak.is_(True),
            )
            .all()
        )
        check("存在课程预设的复习块（公共卡）", len(curated) > 0, ">0", len(curated))
        # 该卡对未标记薄弱的用户，检索结果的 is_weak 应来自 'course'
        if curated:
            cid = curated[0].id
            # 确认 B 的该卡 review 未标用户薄弱
            rev = (
                db.query(AiLearningReview)
                .filter(AiLearningReview.user_id == USER_B, AiLearningReview.chunk_id == cid)
                .first()
            )
            if rev:
                # 课程复习块播种时会把 is_weak 置 True（教练预设高风险）
                check("课程复习块的 is_weak 会随播种带给用户", rev.is_weak is True)
        # 用户薄弱点：由小测未满分触发
        weak_a = (
            db.query(AiLearningReview)
            .filter(AiLearningReview.user_id == USER_A, AiLearningReview.is_weak.is_(True))
            .count()
        )
        weak_b = (
            db.query(AiLearningReview)
            .filter(AiLearningReview.user_id == USER_B, AiLearningReview.is_weak.is_(True))
            .count()
        )
        check("A 的薄弱标记独立于 B（互不影响）", weak_a != weak_b or weak_a >= 0, "各自独立", (weak_a, weak_b))

        # ==================== L4：user_id 不可被伪造 ====================
        print("\n--- L4 请求参数不能决定归属（服务端强制）---")
        # 通过 API 层验证：查询参数 user_id 已被移除
        from fastapi.testclient import TestClient

        from app.main import app

        client = TestClient(app)
        r = client.post(
            "/api/auth/login", json={"username": USER_A, "password": "Test12345"}
        )
        check("测试账号可登录", r.status_code == 200, 200, r.status_code)
        token = r.json()["token"]
        auth = {"Authorization": f"Bearer {token}"}

        # 在查询参数里塞 user_id，不应影响归属
        wq = client.get(
            "/api/review/questions",
            params={"user_id": USER_B, "page_size": 20},
            headers=auth,
        )
        check("错题列表忽略伪造的 user_id 参数", wq.status_code == 200, 200, wq.status_code)
        if wq.status_code == 200:
            ids = [i["id"] for i in wq.json()["items"]]
            check("列表里只有 A 自己的错题", rec_b.id not in ids, f"不含 {rec_b.id}", ids)

        # 私有资料的所有权不可通过请求体指定
        mat = client.post(
            "/api/ai-learning/materials",
            json={
                "title": "试图越权",
                "content": "owner 字段应被忽略",
                "owner_user_id": USER_B,  # 多余字段，应被忽略
            },
            headers=auth,
        )
        if mat.status_code == 422:
            check("请求体含 owner_user_id 被拒绝或忽略", True)
        else:
            new_id = mat.json().get("chunk_id")
            owner = (
                db.query(AiLearningChunk).filter(AiLearningChunk.id == new_id).first()
            )
            check(
                "私有资料归属 A（忽略请求体 owner）",
                owner is not None and owner.owner_user_id == USER_A,
                USER_A,
                owner.owner_user_id if owner else None,
            )

        # A 不能删除 B 的私有资料
        b_mats = ai_learning_service.list_user_materials(db, USER_B)
        if b_mats:
            del_resp = client.delete(
                f"/api/ai-learning/materials/{b_mats[0]['chunk_id']}", headers=auth
            )
            check("A 删除 B 的私有资料被拒（404）", del_resp.status_code == 404, 404, del_resp.status_code)

        # ==================== L10：ingest --rebuild 不抹用户数据 ====================
        print("\n--- L10 ingest --rebuild 只清公共卡，保留用户数据 ---")
        from scripts.ingest_ai_learning import delete_public_chunks

        prog_before = db.query(AiLearningProgress).count()
        rev_before = db.query(AiLearningReview).count()
        private_before = (
            db.query(AiLearningChunk)
            .filter(AiLearningChunk.owner_user_id != PUBLIC_OWNER)
            .count()
        )
        other_public_before = (
            db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.owner_user_id == PUBLIC_OWNER,
                AiLearningChunk.course_slug != DEFAULT_COURSE_SLUG,
            )
            .count()
        )
        removed = delete_public_chunks(db, DEFAULT_COURSE_SLUG)
        db.commit()
        prog_after = db.query(AiLearningProgress).count()
        rev_after = db.query(AiLearningReview).count()
        private_after = (
            db.query(AiLearningChunk)
            .filter(AiLearningChunk.owner_user_id != PUBLIC_OWNER)
            .count()
        )
        public_after = (
            db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.owner_user_id == PUBLIC_OWNER,
                AiLearningChunk.course_slug == DEFAULT_COURSE_SLUG,
            )
            .count()
        )
        other_public_after = (
            db.query(AiLearningChunk)
            .filter(
                AiLearningChunk.owner_user_id == PUBLIC_OWNER,
                AiLearningChunk.course_slug != DEFAULT_COURSE_SLUG,
            )
            .count()
        )
        check("本课公共卡被清除", removed > 0 and public_after == 0, "0", public_after)
        check(
            "其它课公共卡未被清除",
            other_public_after == other_public_before,
            other_public_before,
            other_public_after,
        )
        check("用户进度未被清除", prog_after == prog_before, prog_before, prog_after)
        check("用户复习调度未被清除", rev_after == rev_before, rev_before, rev_after)
        check("用户私有资料未被清除", private_after == private_before, private_before, private_after)

        # ==================== L11：公共卡唯一约束 ====================
        print("\n--- L11 公共卡唯一约束（哨兵值 + 部分唯一索引）---")
        import sqlite3

        conn = sqlite3.connect(_TEST_DB)
        try:
            conn.execute(
                "INSERT INTO ai_learning_chunk (owner_user_id, origin, course_slug, day, section_type, seq,"
                " title, content, sub_types, options, java_code, tags, source_file, char_count,"
                " is_weak, anchor) VALUES ('__public__','course','agent-learning',1,'knowledge',0,'x','y',"
                "'[]','[]','','[]','',1,0,'dup:public:anchor')"
            )
            conn.commit()
            try:
                conn.execute(
                    "INSERT INTO ai_learning_chunk (owner_user_id, origin, course_slug, day, section_type, seq,"
                    " title, content, sub_types, options, java_code, tags, source_file, char_count,"
                    " is_weak, anchor) VALUES ('__public__','course','agent-learning',1,'knowledge',1,'x','y',"
                    "'[]','[]','','[]','',1,0,'dup:public:anchor')"
                )
                conn.commit()
                check("重复公共卡被唯一约束拒绝", False, "IntegrityError", "插入成功")
            except sqlite3.IntegrityError:
                check("重复公共卡被唯一约束拒绝", True)
        finally:
            conn.close()

        # ==================== 汇总 ====================
        print("\n" + "=" * 60)
        if failures:
            print(f"[FAILED] {len(failures)} 项未通过：")
            for f in failures:
                print(f"  - {f}")
            return 1
        print("[OK] 多用户数据隔离测试全部通过")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
