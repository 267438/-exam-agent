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


def create_tables() -> None:
    """按 ORM 定义建表（开发期够用，不引入 Alembic）。

    注意：``create_all`` 只建**缺失的表**，**不会给已存在的表补列**。
    给模型加字段后，本地 SQLite 需要手工 ``ALTER TABLE`` 或删库重建。
    """
    from app import models  # noqa: F401  导入以完成 metadata 注册

    Base.metadata.create_all(bind=engine)


def get_db():
    """获取数据库会话的依赖注入函数。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
