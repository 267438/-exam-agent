"""
配置模块：读取环境变量、模型名称、API Key
"""

import os
from dotenv import load_dotenv

# 加载 .env 文件
load_dotenv()

# LLM API 配置
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_MODEL_NAME = os.getenv("LLM_MODEL_NAME", "gpt-4o-mini")

# 应用配置
APP_TITLE = os.getenv("APP_TITLE", "个人考公 Agent")
APP_PAGE_ICON = os.getenv("APP_PAGE_ICON", "📚")

# 上下文窗口配置（保留最近 N 轮对话）
MAX_HISTORY_TURNS = int(os.getenv("MAX_HISTORY_TURNS", "20"))


def validate_config() -> list[str]:
    """
    校验必要配置是否已填写，返回缺失项列表。
    """
    missing = []
    if not LLM_API_KEY:
        missing.append("LLM_API_KEY")
    return missing
