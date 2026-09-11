"""
学习 Agent - Streamlit 主入口

三块主区域刻意分开：「当前课」= Agent 学习轨道（修本仓库，8 天固定课）；
「自定义课」= 自定义课程轨道（任意科目，如 Java）；两套课表互不混渲染，
避免两边的 Day 数字撞车。
"""

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent
_BACKEND_ROOT = _REPO_ROOT / "backend"
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

import streamlit as st
from pydantic import ValidationError
from utils.config import APP_TITLE, APP_PAGE_ICON, MAX_HISTORY_TURNS
from memory.session_memory import (
    get_chat_history,
    add_message,
    clear_history,
    get_display_messages,
)

try:
    from app.core.config import settings, validate_config as validate_backend_config
    from app.core.database import SessionLocal, create_tables
    from app.services.llm_service import LLMError
    from app.services.router_service import route_chat
    from app.services.learning_progress_service import (
        GateNotPassed,
        ProgressError,
        RepoCheckFailed,
        advance_if_ready,
        get_current,
        mark_repo_check,
        submit_quiz,
    )
    from app.schemas.custom_learning_schema import CustomGenerateRequest
    from app.services.custom_curriculum_service import (
        CurriculumNotFound,
        GateNotPassed as CustomGateNotPassed,
        ProgressError as CustomProgressError,
        activate as activate_custom_curriculum,
        advance_if_ready as advance_custom_day,
        generate as generate_custom_curriculum,
        get_current as get_custom_current,
        list_curricula,
        submit_practice as submit_custom_practice,
        submit_quiz as submit_custom_quiz,
    )

    create_tables()
    _LEARNING_OK = True
    _CHAT_OK = True
    _CUSTOM_OK = True
    _IMPORT_ERROR = None
except Exception as exc:  # noqa: BLE001
    _LEARNING_OK = False
    _CHAT_OK = False
    _CUSTOM_OK = False
    _IMPORT_ERROR = exc


# ==================== 页面配置 ====================

st.set_page_config(
    page_title=APP_TITLE,
    page_icon=APP_PAGE_ICON,
    layout="centered",
)


def _render_learning_sidebar() -> dict | None:
    """侧栏：当前课指针、两关、进入下一天（Agent 学习轨道，行为不变）。"""
    if not _LEARNING_OK:
        st.caption("学习进度模块未加载")
        return None
    try:
        progress = get_current()
    except ProgressError as exc:
        st.warning(f"读不到学习进度：{exc}")
        return None

    st.subheader("Agent 学习")
    st.caption(f"Day {progress['current_day']} · `{progress['status']}`")
    st.caption("累计完成：" + ("、".join(f"Day {d}" for d in progress["completed_days"]) or "无"))
    st.write(
        f"小测：{'✅ 已提交' if progress['quiz_submitted'] else '❌ 未提交'}  \n"
        f"仓库验收：{'✅ 已通过' if progress['repo_check_passed'] else '❌ 未通过'}"
    )

    answers = st.text_area("当天小测作答", key="learning_quiz", height=120)
    if st.button("提交小测"):
        try:
            progress = submit_quiz(answers)
            st.success("小测已落盘")
            st.rerun()
        except ProgressError as exc:
            st.error(str(exc))

    if st.button("运行仓库验收"):
        try:
            progress = mark_repo_check()
            log = (progress.get("repo_check_log") or "").strip()
            st.success("仓库验收已通过")
            if log:
                st.caption(log[-500:])
            st.rerun()
        except RepoCheckFailed as exc:
            st.error(str(exc))
            if exc.log:
                st.code(exc.log[-1500:])
        except ProgressError as exc:
            st.error(str(exc))

    if st.button("进入下一天"):
        try:
            progress = advance_if_ready()
            st.session_state["switch_to_lesson"] = True
            st.session_state["just_advanced"] = True
            st.success(f"已进入 Day {progress['current_day']}")
            st.rerun()
        except GateNotPassed as exc:
            st.error("还不能翻页，缺少：\n" + "\n".join(f"- {item}" for item in exc.missing))
        except ProgressError as exc:
            st.error(str(exc))

    return progress


def _render_custom_sidebar() -> None:
    """侧栏「自定义学习」：生成课程、展示 active 课、两关、翻页、切换课程。"""
    st.subheader("自定义学习")
    if not _CUSTOM_OK:
        st.caption("自定义课程模块未加载")
        return

    with SessionLocal() as db:
        rows = list_curricula(db, user_id="default")

    # 生成新课程
    with st.form("custom_generate_form"):
        topic = st.text_input("科目（如 Java）", key="custom_topic")
        col_days, col_level = st.columns(2)
        total_days = col_days.number_input(
            "天数（3-14）", min_value=3, max_value=14, value=7, step=1, key="custom_days"
        )
        level = col_level.selectbox("程度", ["零基础", "入门", "进阶"], key="custom_level")
        user_request = st.text_area("补充说明（可选）", height=60, key="custom_request")
        if st.form_submit_button("生成课程"):
            try:
                request = CustomGenerateRequest(
                    topic=topic,
                    total_days=int(total_days),
                    level=level,
                    user_request=user_request,
                    user_id="default",
                )
                with SessionLocal() as db:
                    payload = generate_custom_curriculum(db, request)
                st.session_state["switch_to_custom"] = True
                st.session_state["just_generated_custom"] = True
                st.success(f"已生成《{payload['title']}》共 {payload['total_days']} 天")
                st.rerun()
            except ValidationError as exc:
                st.error("请检查输入：" + "；".join(str(item["msg"]) for item in exc.errors()))
            except LLMError as exc:
                st.error(exc.public_message)
            except ValueError as exc:
                st.error(str(exc))
            except Exception as exc:  # noqa: BLE001
                st.error(f"生成失败：{exc}")

    if not rows:
        st.caption("还没有自定义课程，先生成一份。")
        return

    # 多份课程时切换 active
    if len(rows) > 1:
        options = {
            (row["title"] or row["topic"] or f"课程 {row['curriculum_id']}"): row["curriculum_id"]
            for row in rows
        }
        labels = list(options.keys())
        current_label = next(
            (label for label, cid in options.items() if cid == rows[0]["curriculum_id"]),
            labels[0],
        )
        picked = st.selectbox("切换课程", labels, index=labels.index(current_label), key="custom_pick")
        if st.button("切换到这份课程") and options[picked] != rows[0]["curriculum_id"]:
            with SessionLocal() as db:
                activate_custom_curriculum(db, "default", options[picked])
            st.session_state["switch_to_custom"] = True
            st.rerun()

    active = next((row for row in rows if row["is_active"]), rows[0])
    st.caption(
        f"《{active['title']}》 · Day {active['current_day']} / {active['total_days']} · "
        f"`{active['status']}`"
    )

    try:
        with SessionLocal() as db:
            progress = get_custom_current(db, user_id="default")
    except CurriculumNotFound:
        st.caption("课程异常：激活课程读取失败。")
        return
    except CustomProgressError as exc:
        st.warning(str(exc))
        return
    except LLMError as exc:
        st.warning(exc.public_message)
        return

    st.write(
        f"小测：{'✅ 已提交' if progress['quiz_submitted'] else '❌ 未提交'}  \n"
        f"练习：{'✅ 已提交' if progress['practice_submitted'] else '❌ 未提交'}"
    )

    answers = st.text_area("当天小测作答", key="custom_quiz", height=120)
    if st.button("提交小测（自定义课）"):
        try:
            with SessionLocal() as db:
                submit_custom_quiz(db, "default", answers)
            st.success("小测已落盘")
            st.rerun()
        except CustomProgressError as exc:
            st.error(str(exc))

    practice = st.text_area("当天练习", key="custom_practice", height=120)
    if st.button("提交练习（自定义课）"):
        try:
            with SessionLocal() as db:
                submit_custom_practice(db, "default", practice)
            st.success("练习已落盘")
            st.rerun()
        except CustomProgressError as exc:
            st.error(str(exc))

    if st.button("进入下一天（自定义课）"):
        try:
            with SessionLocal() as db:
                payload = advance_custom_day(db, "default")
            st.session_state["switch_to_custom"] = True
            st.session_state["just_advanced_custom"] = True
            if payload["status"] == "completed":
                st.success("自定义课程已全部完成！")
            else:
                st.success(f"已进入 Day {payload['current_day']}")
            st.rerun()
        except CustomGateNotPassed as exc:
            st.error("还不能翻页，缺少：\n" + "\n".join(f"- {item}" for item in exc.missing))
        except CustomProgressError as exc:
            st.error(str(exc))
        except LLMError as exc:
            st.warning(f"已翻页，但下一天课文生成失败：{exc.public_message}")


def _render_current_lesson(progress: dict | None) -> None:
    """主区域展示当天课文；翻页后这里就是下一天（Agent 学习轨道）。"""
    if not progress:
        st.info("没有可展示的学习进度。")
        return
    if progress["status"] == "completed":
        st.success("本 track 的每一天都已通过门槛，没有新课。")
        return
    lesson = progress.get("lesson") or {}
    title = lesson.get("title") or f"Day {progress['current_day']}"
    st.title(title)
    if st.session_state.get("just_advanced"):
        st.success(f"上一课已完成，当前课是 Day {progress['current_day']}。")
        st.session_state["just_advanced"] = False
    if not lesson.get("exists"):
        st.warning("当天课文文件还不存在。先完成上一课并点击「进入下一天」生成骨架。")
        return
    st.caption(lesson.get("path") or "")
    st.markdown(lesson.get("content") or "")


def _render_custom_lesson() -> None:
    """主区域「自定义课」：展示当前自定义课程当天课文。"""
    if not _CUSTOM_OK:
        st.info("自定义课程模块未加载。")
        return
    if st.session_state.pop("just_generated_custom", False):
        st.success("课程已生成，今天是 Day 1。")
    if st.session_state.pop("just_advanced_custom", False):
        st.success("上一课已完成，已进入下一天。")

    try:
        with SessionLocal() as db:
            progress = get_custom_current(db, user_id="default")
    except CurriculumNotFound:
        st.info("还没有自定义课程。在左侧「自定义学习」里输入科目并点击「生成课程」。")
        return
    except CustomProgressError as exc:
        st.error(str(exc))
        return
    except LLMError as exc:
        st.error(exc.public_message)
        return

    if progress["status"] == "completed":
        st.success(f"《{progress['title']}》已全部完成，没有新课。")
        return

    lesson = progress.get("lesson") or {}
    st.title(lesson.get("title") or f"Day {progress['current_day']}")
    st.caption(
        f"{progress['topic']} · {progress['level']} · "
        f"Day {progress['current_day']} / {progress['total_days']}"
    )
    st.caption(lesson.get("path") or "")
    if not lesson.get("exists"):
        st.warning("当天课文还没有生成，稍后重试或重新进入本页。")
        return
    st.markdown(lesson.get("content") or "")


# ==================== 左侧栏 ====================

with st.sidebar:
    st.title(f"📚 {APP_TITLE}")
    st.divider()

    if st.session_state.pop("switch_to_lesson", False):
        st.session_state.main_panel = "当前课"
    if st.session_state.pop("switch_to_custom", False):
        st.session_state.main_panel = "自定义课"
    if "main_panel" not in st.session_state:
        st.session_state.main_panel = "聊天"
    st.radio("主区域", ["当前课", "自定义课", "聊天"], key="main_panel")

    # 当前阶段选择
    stage = st.selectbox(
        "当前备考阶段",
        ["基础学习", "强化刷题", "冲刺模考", "申论专项"],
    )

    # 模块选择
    module = st.selectbox(
        "对话模块",
        ["通用", "行测", "申论", "错题复盘", "学习计划", "资料总结", "自定义课程"],
    )

    st.divider()
    learning_progress = _render_learning_sidebar()

    st.divider()
    _render_custom_sidebar()

    st.divider()

    # 清空对话按钮
    if st.button("🗑️ 清空对话"):
        clear_history(st.session_state)
        st.rerun()

    st.divider()
    st.caption("胡小冬的专属学习助手")
    st.caption(f"当前阶段：{stage}")


# ==================== 当前课 / 自定义课 ====================

if st.session_state.main_panel == "当前课":
    _render_current_lesson(learning_progress)
    st.stop()

if st.session_state.main_panel == "自定义课":
    _render_custom_lesson()
    st.stop()


# ==================== 配置校验 ====================

if not _CHAT_OK:
    st.warning(f"后端聊天模块未加载：{_IMPORT_ERROR}")
    st.stop()

missing = validate_backend_config(settings)
if missing:
    st.warning(
        f"缺少必要配置项：{', '.join(missing)}，请在 `.env` 或 `backend/.env` 中设置后重启应用。"
    )
    st.stop()


# ==================== 主区域：聊天记录 ====================

st.title(f"{APP_TITLE}")

# 展示欢迎语（仅在没有对话记录时显示）
if "messages" not in st.session_state or len(st.session_state.messages) == 0:
    st.info(
        f"👋 你好胡小冬！我是你的专属学习助手。\n\n"
        f"当前模式：**{stage} - {module}**\n\n"
        f"你可以向我提问行测题目、申论材料、错题复盘，或者让我帮你制定学习计划。"
    )

# 渲染已有聊天记录
for msg in get_display_messages(st.session_state):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])


# ==================== 用户输入与 AI 回复 ====================

if prompt := st.chat_input("输入你的问题、题目或学习需求..."):
    with st.chat_message("user"):
        st.markdown(prompt)

    chat_history = get_chat_history(st.session_state, MAX_HISTORY_TURNS)
    history_for_model = [
        {"role": m["role"], "content": m["content"]}
        for m in chat_history
        if m.get("role") in {"user", "assistant"}
    ]

    db = SessionLocal()
    try:
        with st.spinner("思考中..."):
            reply = route_chat(
                module=module,
                stage=stage,
                user_input=prompt,
                history=history_for_model,
                db=db,
                user_id="default",
            )
    except LLMError as exc:
        st.error(exc.public_message)
        st.stop()
    except Exception:
        st.error("请求处理失败，请查看后端日志。")
        st.stop()
    finally:
        db.close()

    add_message(st.session_state, "user", prompt)
    add_message(st.session_state, "assistant", reply)
    st.rerun()
