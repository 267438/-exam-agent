"""考公专项 API：GET 只读；用户身份只来自 get_current_user。"""
import logging
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.usage_context import QuotaExceededError, UsageAccountingError, usage_scope
from app.models.user import User
from app.schemas.exam_schema import (ActionInput, AdjustInput, AttemptInput, CoachInput, DiagnosticInput, HintInput, PlanConfirm, ReflectionInput, Target)
from app.services.exam_guide import GuideUnavailable, exam_guide
from app.services.exam_learning_service import exam_learning_service as service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/exam", tags=["exam"])


def public(value):
    """防止内部排程快照/答案被预览接口输出。"""
    if isinstance(value, dict):
        return {k: public(v) for k, v in value.items() if not k.startswith("_")}
    if isinstance(value, list):
        return [public(v) for v in value]
    return value


@router.get("/catalog")
def catalog(user: User = Depends(get_current_user)):
    return service.content.catalog()


@router.get("/guide")
def guide(user: User = Depends(get_current_user)):
    """只读须知。认证仍只读查询用户；须知服务不接收会话或 ORM。"""
    try:
        return exam_guide.public_guide()
    except GuideUnavailable as exc:
        logger.error("须知内容暂不可用: %s", exc)
        raise HTTPException(status_code=503, detail="须知内容暂不可用") from None


@router.post("/diagnostics")
def diagnostic(body: DiagnosticInput, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.diagnostic(db, user.id, body.idempotency_key, body.count)


@router.post("/plans/preview")
def preview(body: Target, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return public(service.preview(db, user.id, body.model_dump()))


@router.post("/plans/confirm")
def confirm(body: PlanConfirm, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.confirm(db, user.id, body.model_dump())


@router.get("/today")
def today(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.get_today(db, user.id)


@router.get("/progress")
def progress(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.progress(db, user.id)


@router.get("/tasks/{task_id}")
def task(task_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.get_task(db, user.id, task_id)


@router.post("/tasks/{task_id}/start")
def start(task_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.start(db, user.id, task_id)


@router.post("/tasks/{task_id}/actions")
def action(task_id: int, body: ActionInput, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.action(db, user.id, task_id, body.model_dump())


@router.post("/tasks/{task_id}/attempts")
def attempt(task_id: int, body: AttemptInput, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.submit(db, user.id, task_id, body.model_dump())


@router.post("/tasks/{task_id}/hints")
def hint(task_id: int, body: HintInput, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.hint(db, user.id, task_id, body.model_dump())


@router.post("/tasks/{task_id}/attempts/{question_id}/reflection")
def reflection(task_id: int, question_id: str, body: ReflectionInput, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return service.reflect(db, user.id, task_id, question_id, body.error_reason)


@router.post("/plans/{plan_id}/adjust")
def adjust(plan_id: int, body: AdjustInput, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return public(service.adjust(db, user.id, plan_id, body.model_dump()))


@router.post("/tasks/{task_id}/coach")
def coach(task_id: int, body: CoachInput, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.agents.exam_coach_agent import exam_coach_agent
    from app.services.usage_service import usage_service
    # 按ID访问先验证属主，额度不足也不改变他人资源返回404的契约。
    user_id = user.id
    service.get_task(db, user_id, task_id)
    with usage_scope(user_id, "exam_coach"):
        # POST 可执行月切记账；所有 GET 都不调用额度门控。
        usage_service.assert_quota(user_id)
        context = service.coach_context(db, user_id, task_id, body.question_id)
        db.close()
        try:
            reply = exam_coach_agent.run(body.message, context)
            if not reply.strip():
                raise ValueError("empty coach response")
        except QuotaExceededError:
            raise
        except UsageAccountingError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        except Exception as exc:
            logger.exception("专项教练解释失败")
            raise HTTPException(status_code=502, detail="AI解释未完成，已提交作答仍已保存。可继续固定提示与解析；失败调用费用未知，重试可能再次使用额度。") from exc
    return {"reply": reply, "label": "AI解释", "question_id": body.question_id,
            "notice": "解释不修改答案或计划；额度为token，费用以厂商账单为准。"}
