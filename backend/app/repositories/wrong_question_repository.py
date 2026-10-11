"""
错题记录仓储层：封装错题数据的数据库操作
"""

from sqlalchemy.orm import Session
from app.repositories.transaction import commit
from sqlalchemy import desc

from app.models.wrong_question import WrongQuestion


class WrongQuestionRepository:
    """错题记录数据访问。"""

    def __init__(self, db: Session):
        """初始化仓储，注入数据库会话。"""
        self.db = db

    def get_by_id(self, question_id: int, user_id: str) -> WrongQuestion | None:
        """
        根据 ID 获取单条错题记录。

        ★ **必须带属主条件**（CHG-010 / 方案 L8）。
        旧实现只按数字主键查询，导致任何登录用户都能读/改/删他人错题——
        这是本项目最大的水平越权面。`user_id` 为必填参数，无默认值。
        """
        return (
            self.db.query(WrongQuestion)
            .filter(
                WrongQuestion.id == question_id,
                WrongQuestion.user_id == user_id,
            )
            .first()
        )

    def get_list(
        self,
        user_id: str,
        module: str | None = None,
        mastery_level: int | None = None,
        page: int = 1,
        page_size: int = 20,
        due_as_of: str | None = None,
        due_modules: list[str] | None = None,
    ) -> tuple[list[WrongQuestion], int]:
        """
        分页获取错题列表。

        Args:
            user_id: 用户标识
            module: 按模块筛选（可选）
            mastery_level: 按掌握状态筛选（可选）
            page: 页码（从1开始）
            page_size: 每页数量
            due_as_of: 若给出，只留复习日已到且未掌握（mastery < 2）的记录
            due_modules: 与 due_as_of 合用，限制模块白名单

        Returns:
            (记录列表, 总数量) 的元组
        """
        query = self.db.query(WrongQuestion).filter(WrongQuestion.user_id == user_id)

        if due_as_of is not None:
            query = query.filter(
                WrongQuestion.next_review_date.isnot(None),
                WrongQuestion.next_review_date != "",
                WrongQuestion.next_review_date <= due_as_of,
                WrongQuestion.mastery_level < 2,
            )
            if due_modules:
                query = query.filter(WrongQuestion.module.in_(list(due_modules)))
        if module:
            query = query.filter(WrongQuestion.module == module)
        if mastery_level is not None:
            query = query.filter(WrongQuestion.mastery_level == mastery_level)

        total = query.count()
        items = (
            query.order_by(desc(WrongQuestion.created_at))
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return items, total

    def create(self, data: dict) -> WrongQuestion:
        """创建错题记录。"""
        record = WrongQuestion(**data)
        self.db.add(record)
        commit(self.db)
        self.db.refresh(record)
        return record

    def update(self, question_id: int, data: dict, user_id: str) -> WrongQuestion | None:
        """
        更新错题记录。

        ★ 归属校验由 `get_by_id(question_id, user_id)` 完成：
        他人的记录查不到 → 返回 None → API 层给 404（而非 403，避免泄漏 ID 是否存在）。
        """
        record = self.get_by_id(question_id, user_id)
        if not record:
            return None
        for key, value in data.items():
            setattr(record, key, value)
        commit(self.db)
        self.db.refresh(record)
        return record

    def delete(self, question_id: int, user_id: str) -> bool:
        """删除错题记录（同样带属主校验，他人记录返回 False）。"""
        record = self.get_by_id(question_id, user_id)
        if not record:
            return False
        self.db.delete(record)
        commit(self.db)
        return True
