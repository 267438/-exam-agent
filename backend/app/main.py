from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.chat import router as chat_router
from app.api.plan import router as plan_router
from app.api.review import router as review_router
from app.api.material import router as material_router
from app.api.profile import router as profile_router
from app.api.learning import router as learning_router
from app.api.custom_learning import router as custom_learning_router
from app.core.database import create_tables


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例。"""
    app = FastAPI(
        title="学习 Agent API",
        description="学习 Agent 后端 API 服务",
        version="0.1.0",
    )

    # CORS 配置，允许前端访问
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 开发期建表：只建缺失的表，不做列迁移（见 core/database.py 注释）
    create_tables()

    # 注册路由
    app.include_router(chat_router)
    app.include_router(plan_router)
    app.include_router(review_router)
    app.include_router(material_router)
    app.include_router(profile_router)
    app.include_router(learning_router)
    app.include_router(custom_learning_router)

    return app


app = create_app()
