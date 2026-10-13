"""实战剧场 API。身份只来自 get_current_user；GET 不写库、不调用模型。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.theater_schema import AdvanceInput, DecisionInput, EventInput, FinishInput
from app.services.theater_service import TheaterError, theater_service

router = APIRouter(prefix="/api/theater", tags=["theater"])


def _call(action):
    try:
        return action()
    except TheaterError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from None


@router.get("/cases")
def cases(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _call(lambda: theater_service.list_cases(db, user.id))


@router.post("/cases/{slug}/runs")
def start(slug: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _call(lambda: theater_service.start(db, user.id, slug))


@router.get("/runs")
def runs(status: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _call(lambda: theater_service.list_runs(db, user.id, status))


@router.get("/runs/{run_id}")
def run(run_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _call(lambda: theater_service.get_run(db, user.id, run_id))


@router.post("/runs/{run_id}/events")
def events(run_id: str, body: EventInput, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _call(lambda: theater_service.record_event(db, user.id, run_id, body.model_dump()))


@router.post("/runs/{run_id}/decisions")
def decisions(run_id: str, body: DecisionInput, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _call(lambda: theater_service.decide(db, user.id, run_id, body.model_dump()))


@router.post("/runs/{run_id}/advance")
def advance(run_id: str, body: AdvanceInput, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _call(lambda: theater_service.advance(db, user.id, run_id, body.model_dump()))


@router.post("/runs/{run_id}/finish")
def finish(run_id: str, body: FinishInput, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _call(lambda: theater_service.finish(db, user.id, run_id, body.model_dump()))


@router.post("/runs/{run_id}/abandon")
def abandon(run_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _call(lambda: theater_service.abandon(db, user.id, run_id))


@router.post("/runs/{run_id}/replay")
def replay(run_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _call(lambda: theater_service.replay(db, user.id, run_id))


@router.get("/runs/{run_id}/recap")
def recap(run_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _call(lambda: theater_service.recap(db, user.id, run_id))
