"""
Orchestrator Agent：根据模块类型调度专项 Agent
"""

from app.agents.base_agent import BaseAgent
from app.agents.custom_learning_agent import CustomLearningAgent
from app.agents.general_agent import GeneralAgent
from app.agents.practice_agent import PracticeAgent
from app.agents.essay_agent import EssayAgent
from app.agents.planning_agent import PlanningAgent
from app.agents.review_agent import ReviewAgent
from app.agents.material_agent import MaterialAgent

# 模块到 Agent 的映射
_AGENT_MAP: dict[str, BaseAgent] = {
    "通用": GeneralAgent(),
    "行测": PracticeAgent(),
    "申论": EssayAgent(),
    "学习计划": PlanningAgent(),
    "错题复盘": ReviewAgent(),
    "资料总结": MaterialAgent(),
    "自定义课程": CustomLearningAgent(),
}

# 默认 Agent
_DEFAULT_AGENT = GeneralAgent()


class OrchestratorAgent:
    """调度器 Agent，根据模块类型选择专项 Agent 执行。"""

    def dispatch(self, module: str, user_input: str, context: dict) -> str:
        """
        根据模块类型路由到对应的专项 Agent。

        Args:
            module: 模块名称
            user_input: 用户输入
            context: 上下文信息

        Returns:
            助手回复文本
        """
        agent = _AGENT_MAP.get(module, _DEFAULT_AGENT)
        return agent.run(user_input, context)


# 全局调度器单例
orchestrator = OrchestratorAgent()
