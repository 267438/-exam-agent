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
    llm_model_name: str = os.getenv("LLM_MODEL_NAME", "deepseek-flash")

    # 应用配置
    app_env: str = os.getenv("APP_ENV", "development")
    app_title: str = os.getenv("APP_TITLE", "学习 Agent")

    # 上下文窗口配置（保留最近 N 轮对话）
    max_history_turns: int = int(os.getenv("MAX_HISTORY_TURNS", "20"))

    # 数据库配置
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./exam_agent.db")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        # .env 里还有 APP_PAGE_ICON 等非本 Settings 管的键：
        # pydantic-settings v2 默认 extra_forbidden，遇到就整包 ValidationError，
        # 会让后端模块整体加载失败（表现为「后端聊天模块未加载」）。
        extra = "ignore"


def validate_config(settings: Settings) -> list[str]:
    """校验必要配置是否已填写，返回缺失项列表。"""
    missing = []
    if not settings.llm_api_key:
        missing.append("LLM_API_KEY")
    return missing


# 全局配置单例
settings = Settings()
