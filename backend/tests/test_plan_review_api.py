"""计划 / 错题闭环接口测试。

**不调真实模型**（``llm_service.chat_completion`` 被替换成固定文本桩），
数据库指向临时目录，绝不碰开发库 ``exam_agent.db``。

可独立运行::

    cd backend && python tests/test_plan_review_api.py

也兼容 pytest（函数名以 ``test_`` 开头）。
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
from pathlib import Path

# 必须在导入 app 之前改掉数据库地址并垫一个假 key：
# 1) 避免污染开发库；2) 避免 OpenAI() 因缺 key 在导入期就抛异常
_TMP_DIR = Path(tempfile.mkdtemp(prefix="exam-agent-api-test-"))
os.environ.setdefault("LLM_API_KEY", "test-key")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DIR.as_posix()}/test.db"

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402  导入即建表
from app.services.llm_service import llm_service  # noqa: E402
from app.services.review_service import extract_error_type  # noqa: E402

FAKE_PLAN = (
    "【阶段目标】两周内把数量关系正确率提到 70%。\n"
    "【每日安排】19:00-20:00 专项练习，20:00-20:30 错题复盘。\n"
    "【检查标准】当天 20 题正确率 ≥ 70% 且错题全部归档。"
)
FAKE_ANALYSIS = (
    "【错题类型】工程问题\n"
    "【错误原因】计算错误：把总工作量设为 1 后忘了乘人数\n"
    "【正确方法】先定总工作量，再按效率分配\n"
    "【下次避免方法】列式后回头检查一遍单位与人数"
)

_original_chat_completion = llm_service.chat_completion
_original_chat_turn = llm_service.chat_turn

# 记录每次调用的模块与消息，便于断言注入内容
CAPTURED: list[dict] = []


def _fake_chat_completion(messages, stream=False, temperature=None, module=None):
    """固定文本桩。"""
    CAPTURED.append({"module": module, "messages": messages, "temperature": temperature})
    if module == "学习计划":
        return FAKE_PLAN
    if module == "错题复盘":
        return FAKE_ANALYSIS
    return "（测试桩未覆盖的模块）"


def _fake_chat_turn(messages, *, temperature=None, module=None, tools=None):
    """对话路径现在走 chat_turn（可带学习工具）。"""
    content = _fake_chat_completion(messages, temperature=temperature, module=module)
    return {"role": "assistant", "content": content}


def _client() -> TestClient:
    llm_service.chat_completion = _fake_chat_completion
    llm_service.chat_turn = _fake_chat_turn
    return TestClient(app)


def _restore() -> None:
    llm_service.chat_completion = _original_chat_completion
    llm_service.chat_turn = _original_chat_turn


PLAN_PAYLOAD = {
    "target_exam": "省考",
    "current_stage": "基础学习",
    "daily_study_hours": 3,
    "weak_modules": ["数量关系"],
    "user_request": "帮我制定两周计划",
    "user_id": "default",
}

REVIEW_PAYLOAD = {
    "question": "一项工程，甲独做 10 天完成，乙独做 15 天完成，两人合作几天完成？",
    "user_answer": "5 天",
    "correct_answer": "6 天",
    "module": "行测",
    "user_id": "default",
}


# --------------------------------------------------------------------------- #
# 计划闭环
# --------------------------------------------------------------------------- #
def test_plan_generate_and_list() -> None:
    client = _client()
    try:
        resp = client.post("/api/plan/generate", json=PLAN_PAYLOAD)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["plan_text"] == FAKE_PLAN
        assert body["plan_id"] is not None, "计划必须落库并回传 ID"

        listing = client.get("/api/plan/list", params={"user_id": "default"})
        assert listing.status_code == 200
        data = listing.json()
        assert data["total"] >= 1, "GET /api/plan/list 应该能查出来刚生成的计划"
        assert data["items"][0]["plan_text"] == FAKE_PLAN
        assert data["items"][0]["weak_modules"] == ["数量关系"]
    finally:
        _restore()


# --------------------------------------------------------------------------- #
# 错题闭环
# --------------------------------------------------------------------------- #
def test_review_analyze_and_list() -> None:
    client = _client()
    try:
        resp = client.post("/api/review/analyze", json=REVIEW_PAYLOAD)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["analysis"] == FAKE_ANALYSIS
        assert body["error_type"] == "计算错误", f"错因抽取不对：{body['error_type']}"
        assert body["question_id"] is not None

        listing = client.get("/api/review/list", params={"user_id": "default"})
        assert listing.status_code == 200
        data = listing.json()
        assert data["total"] >= 1
        assert data["items"][0]["module"] == "行测"
        assert data["items"][0]["error_type"] == "计算错误"
    finally:
        _restore()


def test_error_type_extraction_fallbacks() -> None:
    # 1) 小节里命中标准分类
    assert extract_error_type("【错误原因】审题失误：看漏了“至少”") == "审题失误"
    assert extract_error_type("【错误原因】**方法不当**：用了特值法") == "方法不当"

    # 2) 小节里没有标准分类时，只有「短标签」才被采纳
    assert extract_error_type("【错误原因】没找到明显归类的原因") == "没找到明显归类的原因"
    assert extract_error_type("【错误原因】主要归为两类，按可能性排序：\n1. 效率算错") == "未分类"

    # 3) 没有该小节时退到全文扫描
    assert extract_error_type("没有任何小节标题，只提到计算错误") == "计算错误"
    assert extract_error_type("完全无关的文本") == "未分类"


def test_error_type_extraction_on_real_model_output() -> None:
    """回归：一次真实模型输出（模型把主因写在多行小节的第二条），应抽到主因而不是那句总结。"""
    real_analysis = (
        "【错题类型】工程问题\n"
        "【错误原因】\n"
        "\n"
        "主要归为两类，按可能性排序：\n"
        "\n"
        "1. **计算错误（最可能）**：把效率和算成了 1/5。\n"
        "2. **方法不当**：直接用分数硬算，没有用设特值法。\n"
        "【正确方法】设总量为最小公倍数 30\n"
    )
    assert extract_error_type(real_analysis) == "计算错误"


# --------------------------------------------------------------------------- #
# 落库的独立证据（直接查 SQLite，不经过 ORM）
# --------------------------------------------------------------------------- #
def test_rows_actually_in_sqlite() -> None:
    client = _client()
    try:
        client.post("/api/plan/generate", json=PLAN_PAYLOAD)
        client.post("/api/review/analyze", json=REVIEW_PAYLOAD)
    finally:
        _restore()

    conn = sqlite3.connect(_TMP_DIR / "test.db")
    try:
        plans = conn.execute("select count(*) from study_plans").fetchone()[0]
        wrongs = conn.execute("select count(*) from wrong_questions").fetchone()[0]
        error_type = conn.execute("select error_type from wrong_questions order by id desc limit 1").fetchone()[0]
    finally:
        conn.close()

    assert plans >= 1, "study_plans 应该有记录"
    assert wrongs >= 1, "wrong_questions 应该有记录"
    assert error_type == "计算错误"


# --------------------------------------------------------------------------- #
# 聊天注入：最近计划 / 近期错因
# --------------------------------------------------------------------------- #
def test_chat_injects_recent_plans_and_errors() -> None:
    client = _client()
    try:
        client.post("/api/plan/generate", json=PLAN_PAYLOAD)
        client.post("/api/review/analyze", json=REVIEW_PAYLOAD)

        CAPTURED.clear()
        resp = client.post(
            "/api/chat",
            json={"module": "学习计划", "message": "这周怎么安排？", "history": []},
        )
        assert resp.status_code == 200, resp.text
        system = CAPTURED[-1]["messages"][0]["content"]
        assert "【历史学习计划" in system, "学习计划模块应注入最近计划摘要"
        assert "【学习者档案】" in system, "system prompt 应始终带档案段"
        assert CAPTURED[-1]["module"] == "学习计划"

        CAPTURED.clear()
        resp = client.post(
            "/api/chat",
            json={"module": "错题复盘", "message": "我还有哪些老毛病？", "history": []},
        )
        assert resp.status_code == 200, resp.text
        system = CAPTURED[-1]["messages"][0]["content"]
        assert "【近期错因" in system, "错题复盘模块应注入近期错因"
        assert "计算错误" in system
    finally:
        _restore()


def test_chat_still_works_without_profile() -> None:
    """回归：无档案、无历史时，聊天主链路不受影响。"""
    client = _client()
    try:
        CAPTURED.clear()
        resp = client.post(
            "/api/chat",
            json={"module": "通用", "message": "你好", "history": [], "user_id": "nobody"},
        )
        assert resp.status_code == 200, resp.text
        system = CAPTURED[-1]["messages"][0]["content"]
        assert "没有持久化档案" in system
        assert "【历史学习计划" not in system
    finally:
        _restore()


# --------------------------------------------------------------------------- #
# 独立运行入口
# --------------------------------------------------------------------------- #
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
