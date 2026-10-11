"""
配置模块：读取环境变量，提供统一配置对象
"""

import os
from dotenv import load_dotenv
from pydantic_settings import BaseSettings

# 加载 .env 文件
load_dotenv()


class Settings(BaseSettings):
    """应用配置。"""

    # LLM API 配置
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_base_url: str = os.getenv("LLM_BASE_URL", "https://api.deepseek.com")
    # 官方模型名（https://api-docs.deepseek.com/quick_start/pricing）：
    #   deepseek-flash   = DeepSeek-V4.1-Flash（默认，支持非思考/思考模式，1M 上下文）
    #   deepseek-v4-pro  = DeepSeek-V4-Pro-0813
    # 旧名 deepseek-v4-flash 仍被 API 接受，但对应模型已退役、请求实际由 V4.1-Flash 承接。
    llm_model_name: str = os.getenv("LLM_MODEL_NAME", "deepseek-flash")

    # ==================== 生成内容 AI 审查配置（CHG-026） ====================
    # 审查模型：**独立厂商 + 独立密钥**，异源才有交叉验证意义。
    # 三项任一为空 → 审查接口 503、前端不渲染「AI 审查」按钮。
    #
    # ★ 刻意**不**加入 validate_config 的必填项：缺失不得阻断后端启动。
    # ★ 严禁在审查路径上回落到上面的 LLM_* —— 那会变成「以为独立审查、实际主模型自评」。
    review_llm_base_url: str = os.getenv("REVIEW_LLM_BASE_URL", "")
    review_llm_api_key: str = os.getenv("REVIEW_LLM_API_KEY", "")
    review_llm_model_name: str = os.getenv("REVIEW_LLM_MODEL_NAME", "")

    # 应用配置
    app_env: str = os.getenv("APP_ENV", "development")
    app_title: str = os.getenv("APP_TITLE", "个人考公 Agent")

    # 上下文窗口配置（保留最近 N 轮对话）
    max_history_turns: int = int(os.getenv("MAX_HISTORY_TURNS", "20"))

    # 数据库配置
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./exam_agent.db")
    db_pool_size: int = 5
    db_max_overflow: int = 5
    db_pool_timeout_seconds: int = 10
    db_connect_timeout_seconds: int = 10

    # ==================== 认证配置（CHG-010） ====================
    # 令牌签名密钥。【必填】：缺失时 app/main.py 的 startup 会拒绝启动。
    # 不得使用随机默认值——否则每次重启令牌全失效，且问题极隐蔽。
    auth_secret_key: str = os.getenv("AUTH_SECRET_KEY", "")
    # 令牌有效期（小时）
    auth_token_ttl_hours: int = int(os.getenv("AUTH_TOKEN_TTL_HOURS", "24"))
    # 是否开放自助注册
    registration_open: bool = os.getenv("REGISTRATION_OPEN", "true").lower() in ("1", "true", "yes")
    # 登录限流：窗口秒数 / 窗口内最大失败次数 / 锁定时长秒数
    login_attempt_window_seconds: int = int(os.getenv("LOGIN_ATTEMPT_WINDOW_SECONDS", "60"))
    login_max_attempts: int = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))
    login_lockout_seconds: int = int(os.getenv("LOGIN_LOCKOUT_SECONDS", "60"))
    # PBKDF2 迭代次数
    password_pbkdf2_iterations: int = int(os.getenv("PASSWORD_PBKDF2_ITERATIONS", "600000"))

    # 大模型学习知识库配置
    # 笔记目录，相对 backend/ 解析；也可用绝对路径覆盖
    ai_learning_docs_dir: str = os.getenv("AI_LEARNING_DOCS_DIR", "../docs/ai-learning")
    # 检索返回的知识卡数量
    ai_learning_top_k: int = int(os.getenv("AI_LEARNING_TOP_K", "4"))
    # 注入 prompt 的知识块总字符上限（控制数据外发面）
    ai_learning_max_context_chars: int = int(os.getenv("AI_LEARNING_MAX_CONTEXT_CHARS", "12000"))
    # 单张知识卡的字符上限，超出则截断（保留首部 + 面试题段）
    ai_learning_max_chunk_chars: int = int(os.getenv("AI_LEARNING_MAX_CHUNK_CHARS", "4000"))

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


def validate_config(settings: Settings) -> list[str]:
    """校验必要配置是否已填写，返回缺失项列表。

    ⚠️ 本函数在 backend 侧由 `app/main.py` 的 startup 显式调用（CHG-010 / L13）。
    历史上它只被根目录旧 Streamlit 的 `app.py` 调用，因此「往这里加校验」
    并不会让 FastAPI 启动失败——务必保持 startup 的调用不被删除。
    """
    missing = []
    if settings.app_env == "production":
        from sqlalchemy.engine import make_url

        if make_url(settings.database_url).get_backend_name() != "postgresql":
            missing.append("DATABASE_URL (production requires PostgreSQL)")
    if not settings.llm_api_key:
        missing.append("LLM_API_KEY")
    if not settings.auth_secret_key:
        missing.append("AUTH_SECRET_KEY")
    return missing


# 全局配置单例
settings = Settings()
