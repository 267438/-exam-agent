"""实战剧场数据访问。user_id 必填，按主键读取必须带属主条件。"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.theater import TheaterEvent, TheaterRun


class TheaterRepository:
    def __init__(self, db: Session):
        self.db = db

    def lock(self, user_id: str, run_id: str) -> TheaterRun | None:
        statement = (
            select(TheaterRun)
            .where(TheaterRun.id == run_id, TheaterRun.user_id == user_id)
            .with_for_update()
        )
        return self.db.scalars(statement).one_or_none()

    def get(self, user_id: str, run_id: str) -> TheaterRun | None:
        statement = select(TheaterRun).where(TheaterRun.id == run_id, TheaterRun.user_id == user_id)
        return self.db.scalars(statement).one_or_none()

    def active_for_case(self, user_id: str, case_slug: str) -> TheaterRun | None:
        statement = select(TheaterRun).where(
            TheaterRun.user_id == user_id,
            TheaterRun.case_slug == case_slug,
            TheaterRun.status == "active",
        )
        return self.db.scalars(statement).one_or_none()

    def latest_completed(self, user_id: str, case_slug: str) -> TheaterRun | None:
        statement = (
            select(TheaterRun)
            .where(
                TheaterRun.user_id == user_id,
                TheaterRun.case_slug == case_slug,
                TheaterRun.status == "completed",
            )
            .order_by(TheaterRun.completed_at.desc(), TheaterRun.started_at.desc())
        )
        return self.db.scalars(statement).first()

    def list_runs(self, user_id: str, status: str | None) -> list[TheaterRun]:
        statement = select(TheaterRun).where(TheaterRun.user_id == user_id)
        if status is not None:
            statement = statement.where(TheaterRun.status == status)
        statement = statement.order_by(TheaterRun.updated_at.desc())
        return list(self.db.scalars(statement).all())

    def events(self, user_id: str, run_id: str) -> list[TheaterEvent]:
        statement = (
            select(TheaterEvent)
            .where(TheaterEvent.user_id == user_id, TheaterEvent.run_id == run_id)
            .order_by(TheaterEvent.seq)
        )
        return list(self.db.scalars(statement).all())

    def find_request(self, user_id: str, client_request_id: str) -> TheaterEvent | None:
        statement = select(TheaterEvent).where(
            TheaterEvent.user_id == user_id,
            TheaterEvent.client_request_id == client_request_id,
        )
        return self.db.scalars(statement).one_or_none()

    def next_seq(self, user_id: str, run_id: str) -> int:
        statement = select(func.max(TheaterEvent.seq)).where(
            TheaterEvent.user_id == user_id,
            TheaterEvent.run_id == run_id,
        )
        current = self.db.scalar(statement)
        return int(current or 0) + 1
