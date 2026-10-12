"""所有查询均带必填属主；写事务先取得 SQLite 写锁，防止读改写竞态。"""
from contextlib import contextmanager
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from app.models.exam_learning import ExamAttempt, ExamPlan, ExamTask


class ExamRepository:
    def __init__(self, db: Session, user_id: str):
        self.db, self.user_id = db, user_id

    @contextmanager
    def write(self):
        # 文本 UPDATE 无 ORM onupdate，也不改用户画像；SQLite 将写操作串行化。
        try:
            self.db.execute(text("UPDATE users SET id=id WHERE id=:uid"), {"uid": self.user_id})
            yield
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    def active_plan(self):
        return self.db.scalar(select(ExamPlan).where(
            ExamPlan.user_id == self.user_id, ExamPlan.status == "active"))

    def plan(self, plan_id: int):
        return self.db.scalar(select(ExamPlan).where(
            ExamPlan.user_id == self.user_id, ExamPlan.id == plan_id))

    def confirmed(self, key: str):
        return self.db.scalar(select(ExamPlan).where(
            ExamPlan.user_id == self.user_id, ExamPlan.confirm_key == key))

    def task(self, task_id: int):
        return self.db.scalar(select(ExamTask).where(
            ExamTask.user_id == self.user_id, ExamTask.id == task_id))

    def task_by_key(self, key: str):
        return self.db.scalar(select(ExamTask).where(
            ExamTask.user_id == self.user_id, ExamTask.task_key == key))

    def tasks(self, plan_id: int | None = None):
        stmt = select(ExamTask).where(ExamTask.user_id == self.user_id)
        if plan_id is not None:
            stmt = stmt.where(ExamTask.plan_id == plan_id)
        return list(self.db.scalars(stmt.order_by(ExamTask.scheduled_date, ExamTask.id)))

    def attempts(self):
        return list(self.db.scalars(select(ExamAttempt).where(
            ExamAttempt.user_id == self.user_id).order_by(ExamAttempt.id)))

    def task_attempts(self, task_id: int):
        return list(self.db.scalars(select(ExamAttempt).where(
            ExamAttempt.user_id == self.user_id, ExamAttempt.task_id == task_id).order_by(ExamAttempt.id)))

    def add(self, row):
        self.db.add(row)
        self.db.flush()

    def archive_wrong(self, data: dict):
        from app.models.wrong_question import WrongQuestion
        # savepoint：普通错题本故障不回滚专项的成绩与复习事务。
        with self.db.begin_nested():
            row = WrongQuestion(user_id=self.user_id, module="考公专项", **data)
            self.db.add(row)
            self.db.flush()
            return row.id
