"""ORM 模型导出。

导入本模块即完成所有表在 ``Base.metadata`` 中的注册 —— ``create_tables()`` 依赖这一点。
"""

from app.models.learning import (
    CustomCurriculumDayModel,
    CustomCurriculumModel,
    StudyPlanModel,
    UserProfileModel,
    WrongQuestionModel,
)

__all__ = [
    "UserProfileModel",
    "StudyPlanModel",
    "WrongQuestionModel",
    "CustomCurriculumModel",
    "CustomCurriculumDayModel",
]
