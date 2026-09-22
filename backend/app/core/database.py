"""
数据库模块：管理数据库连接与引擎
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from app.core.config import settings

engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False} if "sqlite" in settings.database_url else {},
    echo=settings.app_env == "development",
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """SQLAlchemy 模型基类。"""
    pass


def get_db():
    """获取数据库会话的依赖注入函数。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def align_public_course_schema() -> None:
    """幂等对齐公开课 course_slug 列与按课唯一键。启动与 ingest 调用；复制库的测试也应调用。"""
    from app.services.public_course_schema import ensure_public_course_schema

    ensure_public_course_schema(engine)
