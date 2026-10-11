"""
数据库模块：管理数据库连接与引擎
"""

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.model_base import Base


def build_engine(database_url: str):
    """Build one bounded application pool; PostgreSQL timestamps use UTC."""
    url = make_url(database_url)
    options = {"echo": settings.app_env == "development"}
    if url.get_backend_name() == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
        options.update(
            pool_pre_ping=True,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout_seconds,
            connect_args={"connect_timeout": settings.db_connect_timeout_seconds, "options": "-c timezone=UTC"},
        )
    elif url.get_backend_name() == "sqlite":
        options["connect_args"] = {"check_same_thread": False}
    else:
        raise RuntimeError("DATABASE_URL must use PostgreSQL or legacy SQLite")
    return create_engine(url, **options)


engine = build_engine(settings.database_url)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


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
