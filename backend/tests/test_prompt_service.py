"""Prompt 组装单测：**不调模型**，只断言拼装结果与顺序。

可独立运行::

    cd backend && python tests/test_prompt_service.py

也兼容 pytest。
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.schemas.profile_schema import UserProfile  # noqa: E402
from app.services.prompt_service import build_profile_block, build_system_prompt  # noqa: E402

PROFILE = UserProfile(
    name="胡小冬",
    target_exam="省考",
    current_stage="基础学习",
    daily_study_hours=3,
    weak_modules=["数量关系", "资料分析"],
    exam_countdown_days=90,
)

MODULE_PROMPT_SENTENCE = "【题型判断】"


def test_module_prompt_present() -> None:
    prompt = build_system_prompt(module="行测", stage="强化刷题")
    assert MODULE_PROMPT_SENTENCE in prompt, "行测模块应带解析模板"
    assert "行测题目解析模板" in prompt
    assert "强化刷题" in prompt, "阶段指令应被拼进去"


def test_profile_injected_when_present() -> None:
    prompt = build_system_prompt(module="行测", profile=PROFILE)
    assert "【学习者档案】" in prompt
    assert "数量关系" in prompt and "资料分析" in prompt
    assert "距考试：90 天" in prompt
    assert "每日可学习时长：3.0 小时" in prompt


def test_profile_absent_declares_unknown() -> None:
    prompt = build_system_prompt(module="行测")
    assert "没有持久化档案" in prompt, "无档案必须显式声明不知道，禁止假装记得"
    assert "【学习者档案】" in prompt


def test_profile_block_always_appended() -> None:
    """档案段必须**始终**存在（有档案给档案，没档案给声明）。"""
    assert "【学习者档案】" in build_profile_block(None)
    assert "没有持久化档案" in build_profile_block({})
    assert "数量关系" in build_profile_block(PROFILE.model_dump())


def test_profile_comes_after_module_prompt() -> None:
    """档案段必须排在模块 prompt 之后，才能覆盖「只问一个问题」这类通用话术。

    注意：公共 prompt 的「长期陪伴规则」里也提到了【学习者档案】，所以要用 ``rindex``
    找**真正被追加的那一段**，用 ``index`` 会命中前面那句引用。
    """
    prompt = build_system_prompt(module="学习计划", stage="基础学习", profile=PROFILE)
    profile_pos = prompt.rindex("【学习者档案】")
    assert profile_pos > prompt.index("【当前模块指令】")
    assert profile_pos > prompt.index("【当前备考阶段】")


def test_injected_notes_appended_last() -> None:
    note = "【历史学习计划（最近 3 条，仅摘要）】\n1. [2026-09-10/省考/基础学习] 两周计划…"
    prompt = build_system_prompt(module="学习计划", profile=PROFILE, injected_notes=[note])
    assert note in prompt
    assert prompt.rstrip().endswith(note.strip()), "注入笔记应排在 system prompt 最末"
    assert prompt.index(note) > prompt.rindex("【学习者档案】")


def test_unknown_module_still_has_common_prompt() -> None:
    prompt = build_system_prompt(module="不存在的模块")
    assert "回答原则" in prompt, "公共 prompt 必须始终存在"
    assert "【当前模块指令】" not in prompt


def test_empty_notes_ignored() -> None:
    base = build_system_prompt(module="通用", profile=PROFILE)
    with_blank = build_system_prompt(module="通用", profile=PROFILE, injected_notes=["", "   "])
    assert base == with_blank, "空笔记不应改变 prompt"


def test_custom_module_prompt_present() -> None:
    """自定义课程模块必须有自己的专项 Prompt，并明确让考公约束让路。"""
    prompt = build_system_prompt(module="自定义课程")
    assert "自定义课程" in prompt
    assert "考公约束在本模块" in prompt, "必须显式声明公共考公约束让路"
    assert "custom_" in prompt, "进度动作必须指向 custom_ 前缀工具"
    assert "【当前模块指令】" in prompt


def test_custom_module_not_polluted_by_gongkao_template() -> None:
    """自定义课程的模块 prompt 不能混进行测解析模板。"""
    prompt = build_system_prompt(module="自定义课程")
    assert "行测题目解析模板" not in prompt
    assert "【题型判断】" not in prompt


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failed: list[str] = []
    for func in tests:
        try:
            func()
        except AssertionError as exc:
            failed.append(f"{func.__name__}: {exc}")
            print(f"FAIL {func.__name__}: {exc}")
        else:
            print(f"PASS {func.__name__}")
    print(f"\n{len(tests) - len(failed)}/{len(tests)} 通过")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
