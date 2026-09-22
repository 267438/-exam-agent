"""
Prompt 身份模型单测：称呼来自认证用户展示名，不得退回固定姓名。

可直接运行，无需 pytest：
    cd backend && python tests/test_prompt_identity.py
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("APP_ENV", "production")
os.environ.setdefault("AUTH_SECRET_KEY", "test-secret-key-for-unit-tests-only")

from app.agents.ai_learning_agent import AiLearningAgent  # noqa: E402
from app.prompts.ai_learning_prompt import AI_LEARNING_PROMPT  # noqa: E402
from app.prompts.common_prompt import get_common_prompt  # noqa: E402
from app.prompts.essay_prompt import ESSAY_PROMPT  # noqa: E402
from app.prompts.material_prompt import MATERIAL_PROMPT  # noqa: E402
from app.prompts.planning_prompt import PLANNING_PROMPT  # noqa: E402
from app.prompts.practice_prompt import PRACTICE_PROMPT  # noqa: E402
from app.prompts.review_prompt import REVIEW_PROMPT  # noqa: E402
from app.services.prompt_service import build_system_prompt  # noqa: E402
from app.services.router_service import prepare_context  # noqa: E402

failures: list[str] = []


def check(name: str, condition: bool, extra: str = "") -> None:
    if condition:
        print(f"  [PASS] {name}")
    else:
        print(f"  [FAIL] {name} {extra}")
        failures.append(name)


print("展示名注入：")
p_a = build_system_prompt(display_name="张三")
p_b = build_system_prompt(display_name="李四")
check("张三出现在称呼句", "张三" in p_a)
check("李四出现在称呼句", "李四" in p_b)
check("两个展示名互不串入", "李四" not in p_a and "张三" not in p_b)

p_empty = build_system_prompt(display_name="")
p_none = build_system_prompt()
check("空展示名不出现胡小冬", "胡小冬" not in p_empty)
check("缺省展示名不出现胡小冬", "胡小冬" not in p_none)
check("空展示名不发明称呼句", "【当前学习者】" not in p_empty)

print("知识块位置：")
marker = "【检索到的学习资料】UNIQUE_KB_MARKER"
p_kb = build_system_prompt(
    module="大模型学习",
    knowledge_block=marker,
    display_name="王五",
)
check("知识块位于 prompt 末尾", p_kb.endswith(marker))
check("称呼句在知识块之前", p_kb.find("王五") < p_kb.rfind(marker))

print("静态 Prompt 资产：")
blobs = [
    get_common_prompt(),
    AI_LEARNING_PROMPT,
    PRACTICE_PROMPT,
    ESSAY_PROMPT,
    PLANNING_PROMPT,
    REVIEW_PROMPT,
    MATERIAL_PROMPT,
]
check("模块 Prompt 不再硬编码胡小冬", all("胡小冬" not in blob for blob in blobs))

print("context 纯数据：")
ctx = prepare_context(
    module="通用",
    stage=None,
    history=[],
    display_name="测试用户",
)
check("display_name 是字符串", ctx.get("display_name") == "测试用户")
check("context 值均非 ORM", all(type(v).__module__ != "app.models.user" for v in ctx.values()))

print("大模型学习 Agent：")
agent = AiLearningAgent()
messages = agent.build_with_knowledge(
    "什么是 Agent",
    {
        "module": "大模型学习",
        "stage": None,
        "history": [],
        "knowledge_block": marker,
        "display_name": "赵六",
    },
)
system = messages[0]["content"]
check("Agent 注入展示名", "赵六" in system)
check("Agent 知识块仍在末尾", system.endswith(marker))

if failures:
    print(f"\n{len(failures)} failed")
    sys.exit(1)
print("\nall passed")
