"""
大模型学习 P1/P2 接口端到端验证脚本。

用法（在 backend/ 目录下执行，需已 ingest 且 .env 配好 LLM key）：
    python tests/verify_ai_learning_api.py            # 默认清理测试账号
    python tests/verify_ai_learning_api.py --keep-user  # 保留测试数据以便人工查看

★ CHG-010：全部端点现已要求登录。
本脚本会先注册一个**临时测试账号**，用其 Bearer 令牌调用全部接口，
验证「新用户从 Day 1 开始、有独立的学习态」，结束后清理该账号的数据。

⚠️ 会真实调用 LLM（产生费用）并写入数据库。所有写入都归属该临时账号，
不会污染真实用户（原 default 用户）的数据。
"""

import json
import os
import sys

sys.path.insert(0, r"D:\fdd\exam-agent\backend")

# 关闭 SQL 回显：engine 在 app.core.database 导入时即按 APP_ENV 决定 echo，
# 因此必须在导入 app.* 之前设置，否则输出会被 SQL 日志淹没。
os.environ.setdefault("APP_ENV", "production")

# Windows 控制台默认 GBK，LLM 回复里的 emoji 会让 print 抛 UnicodeEncodeError。
# 强制 stdout/stderr 用 UTF-8，避免「验证脚本因打印失败而中断」这种假故障。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

KEEP_USER = "--keep-user" in sys.argv
# 用户名需满足 ^[A-Za-z0-9][A-Za-z0-9_-]{2,31}$
TEST_USERNAME = "apiverify01"
TEST_PASSWORD = "verify12345"

client = TestClient(app)


def show(title, resp, keys=None, limit=600):
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")
    print("HTTP", resp.status_code)
    try:
        data = resp.json()
    except Exception:
        print(resp.text[:limit])
        return None
    if keys:
        for k in keys:
            v = data.get(k)
            if isinstance(v, str):
                print(f"  {k}: {v[:limit]}")
            elif isinstance(v, list):
                print(f"  {k}: [{len(v)} items] {json.dumps(v[:3], ensure_ascii=False)[:limit]}")
            else:
                print(f"  {k}: {v}")
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2)[:limit])
    return data


def cleanup() -> None:
    """清理临时测试账号及其全部数据。"""
    from app.core.database import SessionLocal
    from app.models.ai_learning import (
        AiLearningProgress,
        AiLearningReview,
        AiLearningChunk,
    )
    from app.models.user import User
    from app.models.wrong_question import WrongQuestion

    db = SessionLocal()
    try:
        for model in (AiLearningReview, AiLearningProgress):
            db.query(model).filter(model.user_id == TEST_USERNAME).delete(synchronize_session=False)
        db.query(WrongQuestion).filter(
            WrongQuestion.user_id == TEST_USERNAME
        ).delete(synchronize_session=False)
        db.query(AiLearningChunk).filter(
            AiLearningChunk.owner_user_id == TEST_USERNAME
        ).delete(synchronize_session=False)
        db.query(User).filter(User.id == TEST_USERNAME).delete(synchronize_session=False)
        db.commit()
        print(f"\n[CLEANUP] 已清理测试账号 {TEST_USERNAME} 及其数据")
    finally:
        db.close()


def main() -> int:
    # ---------- 0. 鉴权：注册 / 登录 ----------
    print(f"{'=' * 70}\n0. 鉴权 — 注册测试账号 {TEST_USERNAME}\n{'=' * 70}")
    resp = client.post(
        "/api/auth/register",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD, "display_name": "接口验证账号"},
    )
    if resp.status_code == 409:
        print("  账号已存在，改为登录")
        resp = client.post(
            "/api/auth/login",
            json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
        )
    print("HTTP", resp.status_code)
    if resp.status_code not in (200, 201):
        print("  注册/登录失败：", resp.text[:400])
        return 1
    token = resp.json()["token"]
    auth = {"Authorization": f"Bearer {token}"}
    print("  用户:", resp.json()["user"])

    # 未登录必须 401
    anon = client.get("/api/ai-learning/progress")
    print(f"  未带令牌访问 /progress → HTTP {anon.status_code}（期望 401）")

    try:
        # ---------- P1: 检索增强问答 ----------
        show(
            "P1 /api/ai-learning/ask — 什么是 HNSW？和 IVF 什么区别",
            client.post(
                "/api/ai-learning/ask",
                json={"question": "什么是 HNSW？和 IVF 什么区别"},
                headers=auth,
            ),
            keys=["answer", "sources", "knowledge_chars", "retrieval_empty"],
        )

        show(
            "P1 检索为空 — 完全无关的问题",
            client.post(
                "/api/ai-learning/ask",
                json={"question": "红烧肉怎么做才好吃"},
                headers=auth,
            ),
            keys=["answer", "retrieval_empty"],
        )

        # ---------- P2: 进度（新用户应从 Day 1 开始） ----------
        p = show(
            "P2 /api/ai-learning/progress（新用户应为全新进度）",
            client.get("/api/ai-learning/progress", headers=auth),
        )
        if p:
            print("  days 前 6 条状态:", [(x["day"], x["status"]) for x in p["days"][:6]])
            print("  max_unlocked_day =", p["max_unlocked_day"], "（新用户期望 0 或 1）")
            print("  learned_count =", p["learned_count"], "（新用户期望 0）")

        show(
            "P2 /api/ai-learning/outline",
            client.get("/api/ai-learning/outline", headers=auth),
            keys=["total_days", "max_unlocked_day"],
        )

        # ---------- P2: 到期复习（验证 L12 播种生效） ----------
        r = show(
            "P2 /api/ai-learning/review/due（验证新用户复习已播种）",
            client.get("/api/ai-learning/review/due", headers=auth),
            keys=["as_of", "count", "max_overdue_days"],
        )
        if r:
            print(f"  复习项数量 = {r['count']}（新用户已播种则 > 0，方案 L12）")
            for x in r["items"][:3]:
                print(f"    Day {x['day']} weak={x['is_weak']} {x['title'][:30]}")

        # ---------- P2: 取题 ----------
        q = show(
            "P2 /api/ai-learning/quiz（缺省天，新用户应为 Day 1）",
            client.get("/api/ai-learning/quiz", headers=auth),
            keys=["day", "answer_exposed", "note"],
        )
        if q:
            print("  题目数:", len(q["questions"]))
            for item in q["questions"]:
                print(f"    题{item['index']} options={len(item['options'])} {item['content'][:50]}")

        # ---------- P2: 提交判分（故意答错，验证错题落库） ----------
        if q and q["questions"]:
            answers = [{"question_index": i["index"], "answer": "A"} for i in q["questions"]]
            g = show(
                f"P2 /api/ai-learning/quiz/submit?day={q['day']}（全选 A）",
                client.post(
                    "/api/ai-learning/quiz/submit",
                    json={"day": q["day"], "answers": answers},
                    headers=auth,
                ),
                keys=["day", "score", "total", "judged", "next_action", "persisted"],
            )
            if g:
                for it in g["items"][:3]:
                    print(f"    题{it['question_index']}: {it['judgement']} / {it['reason_type']}")
                # 验证 L5：成绩确实落库（旧实现会静默丢弃）
                print(f"  persisted={g.get('persisted')}（错题落库条数）")

        # ---------- P2: 错题本（只应看到自己的） ----------
        w = client.get(
            "/api/review/questions",
            params={"module": "大模型学习", "page_size": 10},
            headers=auth,
        )
        print(f"\n{'=' * 70}\nP2 错题本校验（应只含本人错题）\n{'=' * 70}")
        print("HTTP", w.status_code)
        if w.status_code == 200:
            data = w.json()
            print("  total =", data.get("total"))
            for it in data.get("items", [])[:3]:
                print(f"    [{it['id']}] {it['question'][:40]}... 知识点={it['knowledge_point'][:30]}")

        # ---------- P2: 用户私有资料 + 检索可见性 ----------
        print(f"\n{'=' * 70}\nP2 私有资料：新增 → 列表 → 检索可见\n{'=' * 70}")
        m = client.post(
            "/api/ai-learning/materials",
            json={
                "title": "私有验证资料卡",
                "content": "这是一个用于验证多用户隔离的私有知识点：ZZZUNIQUETOKEN。",
                "day": 1,
                "section_type": "knowledge",
                "tags": ["私有验证"],
            },
            headers=auth,
        )
        print("  新增 HTTP", m.status_code, m.json().get("chunk_id") if m.status_code == 201 else m.text[:200])
        ml = client.get("/api/ai-learning/materials", headers=auth)
        print("  列表 HTTP", ml.status_code, "count =", ml.json().get("count") if ml.status_code == 200 else "-")

        # 检索命中自己的私有资料
        hit = client.post(
            "/api/ai-learning/ask",
            json={"question": "ZZZUNIQUETOKEN 是什么？"},
            headers=auth,
        )
        if hit.status_code == 200:
            sources = hit.json().get("sources", [])
            print("  检索命中来源:", [(s["chunk_id"], s["title"][:24]) for s in sources])

        # ---------- P2: 完成复习并推进间隔 ----------
        if r and r["items"]:
            cid = r["items"][0]["chunk_id"]
            show(
                f"P2 /api/ai-learning/review/{cid}/complete",
                client.post(f"/api/ai-learning/review/{cid}/complete", json={"outcome": "remembered", "recall": "已回忆核心概念和例子并对照讲义。"}, headers=auth),
                keys=["chunk_id", "day", "title", "next_due_date", "interval_days", "review_count"],
            )

        return 0
    finally:
        if KEEP_USER:
            print(f"\n[KEEP] 保留测试账号 {TEST_USERNAME}（--keep-user）")
        else:
            cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
