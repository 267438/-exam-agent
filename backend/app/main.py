import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.chat import router as chat_router
from app.api.plan import router as plan_router
from app.api.review import router as review_router
from app.api.profile import router as profile_router
from app.api.ai_learning import router as ai_learning_router
from app.api.custom_courses import router as custom_courses_router
from app.api.auth import router as auth_router
from app.api.admin_users import router as admin_users_router
from app.api.today import router as today_router
from app.api.exam import router as exam_router
from app.core.config import settings, validate_config
from app.core.database import engine, Base, SessionLocal
import app.models  # noqa: F401 导入所有模型以确保建表

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例。"""
    app = FastAPI(
        title="Exam Agent API",
        description="考公 Agent 后端 API 服务",
        version="0.1.0",
    )

    # CORS 配置，允许前端访问。
    # 除 localhost 外还需放行局域网 IP：用 http://192.168.x.x:3000 打开前端时，
    # 浏览器带的是该 Origin，不在白名单会被拦掉（前端表现为 Failed to fetch）。
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_origin_regex=(
            r"^http://("
            r"localhost|127\.0\.0\.1"
            r"|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
            r"|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
            r"|192\.168\.\d{1,3}\.\d{1,3}"
            r"):3000$"
        ),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 注册路由
    app.include_router(auth_router)
    app.include_router(admin_users_router)
    app.include_router(chat_router)
    app.include_router(plan_router)
    app.include_router(review_router)
    app.include_router(profile_router)
    app.include_router(ai_learning_router)
    app.include_router(custom_courses_router)
    app.include_router(today_router)
    app.include_router(exam_router)

    from app.core.usage_context import QuotaExceededError, UsageAccountingError

    @app.exception_handler(QuotaExceededError)
    async def quota_exceeded_handler(_request, exc: QuotaExceededError):
        """未被端点显式捕获的额度异常也统一 429。"""
        return JSONResponse(status_code=429, content={"detail": str(exc)})

    @app.exception_handler(UsageAccountingError)
    async def usage_accounting_handler(_request, exc: UsageAccountingError):
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    from sqlalchemy.exc import SQLAlchemyError

    @app.exception_handler(SQLAlchemyError)
    async def database_handler(_request, _exc):
        return JSONResponse(status_code=503, content={"detail": "数据库暂不可用，请稍后重试"})

    @app.on_event("startup")
    async def on_startup():
        """
        启动时校验配置并创建数据库表。

        ⚠️ 这里的 validate_config() 调用是**必需的**（CHG-010 / L13）：
        `app/core/config.py:validate_config` 历史上只被根目录旧 Streamlit 的 `app.py`
        调用，`create_app()` 从不调用它。因此「往 config.py 里加校验」并不会让
        FastAPI 启动失败——必须在启动钩子里显式调用，否则缺少 AUTH_SECRET_KEY
        时会静默启动，且令牌行为不可预期。
        """
        missing = validate_config(settings)
        if missing:
            raise RuntimeError(
                "缺少必需配置："
                + "、".join(missing)
                + "。请参考 backend/.env.example 补齐 backend/.env 后重启。"
            )
        if engine.dialect.name == "postgresql":
            from app.core.schema_version import validate_schema_version

            validate_schema_version(engine)
        else:
            Base.metadata.create_all(bind=engine)
            from app.core.database import align_public_course_schema

            align_public_course_schema()
        db = SessionLocal()
        try:
            from app.services.generation_orphan import fail_orphaned_generations

            fail_orphaned_generations(db)
        except Exception:
            logger.exception("启动时收口孤儿生成失败")
            raise
        finally:
            db.close()

    return app


app = create_app()
