"""浏览器验收专用临时服务；合成审核仅在临时目录，不发布正式内容。

python -B tests/serve_exam_preview.py --port 8012
前端运行时设置 BACKEND_URL=http://127.0.0.1:8012 和本文件所示测试密钥。
"""
import argparse
from datetime import timedelta
import json
from unittest.mock import patch
import uvicorn
import test_exam_learning as fixture
from app.models.user import User
from app.services.security import hash_password
from app.agents.exam_coach_agent import exam_coach_agent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8012)
    parser.add_argument("--interrupted", action="store_true", help="仅在临时库模拟8天中断，用于浏览器恢复验收")
    args = parser.parse_args()
    fixture.Base.metadata.create_all(fixture.engine)
    (fixture.TEST_CONTENT / "release.json").write_text(json.dumps(fixture.RELEASE), encoding="utf-8")
    with fixture.SessionLocal() as db:
        db.add_all([User(id=uid, display_name="专项验收（临时）", password_hash=hash_password("ExamPreview123"), is_active=True)
                    for uid in ("exam-preview", "exam-other")])
        db.commit()
        if args.interrupted:
            when = fixture.rules.now() - timedelta(days=8)
            with patch.object(fixture.rules, "now", return_value=when):
                preview = fixture.service.preview(db, "exam-preview", fixture.TARGET)
                fixture.service.confirm(db, "exam-preview", {"target": fixture.TARGET, "basis": preview["basis"], "idempotency_key": "preview-interrupted-001"})
    # 明确桩响应，无付费调用；真实教练只由后端回归验证超时/额度分支。
    exam_coach_agent.run = lambda _message, context: f"【验收桩·AI解释】{context['question_id']}：请先核对时期、单位与所求量，再选择列式。"
    print("TEMP ONLY: exam-preview / ExamPreview123", flush=True)
    try:
        uvicorn.run(fixture.create_app(), host="127.0.0.1", port=args.port)
    finally:
        fixture.engine.dispose()
        fixture.TEMP.cleanup()


if __name__ == "__main__":
    main()
