"""
个人考公 Agent - Streamlit 主入口
"""

import streamlit as st
from utils.config import APP_TITLE, APP_PAGE_ICON, MAX_HISTORY_TURNS, validate_config
from prompts.system_prompt import get_system_prompt
from memory.session_memory import (
    get_chat_history,
    add_message,
    clear_history,
    get_display_messages,
)
from services.llm_service import chat_completion, build_messages


# ==================== 页面配置 ====================

st.set_page_config(
    page_title=APP_TITLE,
    page_icon=APP_PAGE_ICON,
    layout="centered",
)


# ==================== 左侧栏 ====================

with st.sidebar:
    st.title(f"📚 {APP_TITLE}")
    st.divider()

    # 当前阶段选择
    stage = st.selectbox(
        "当前备考阶段",
        ["基础学习", "强化刷题", "冲刺模考", "申论专项"],
    )

    # 模块选择
    module = st.selectbox(
        "对话模块",
        ["通用", "行测", "申论", "错题复盘", "学习计划", "资料总结"],
    )

    st.divider()

    # 清空对话按钮
    if st.button("🗑️ 清空对话"):
        clear_history(st.session_state)
        st.rerun()

    st.divider()
    st.caption("胡小冬的专属考公助手")
    st.caption(f"当前阶段：{stage}")


# ==================== 配置校验 ====================

missing = validate_config()
if missing:
    st.warning(
        f"⚠️ 缺少必要配置项：{', '.join(missing)}，请在 `.env` 文件中设置后重启应用。"
    )
    st.stop()


# ==================== 主区域：聊天记录 ====================

st.title(f"{APP_TITLE}")

# 展示欢迎语（仅在没有对话记录时显示）
if "messages" not in st.session_state or len(st.session_state.messages) == 0:
    st.info(
        f"👋 你好胡小冬！我是你的专属考公助手。\n\n"
        f"当前模式：**{stage} - {module}**\n\n"
        f"你可以向我提问行测题目、申论材料、错题复盘，或者让我帮你制定学习计划。"
    )

# 渲染已有聊天记录
for msg in get_display_messages(st.session_state):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])


# ==================== 用户输入与 AI 回复 ====================

if prompt := st.chat_input("输入你的问题、题目或学习需求..."):
    # 显示用户消息
    with st.chat_message("user"):
        st.markdown(prompt)
    add_message(st.session_state, "user", prompt)

    # 构建消息列表
    system_prompt = get_system_prompt(module)
    chat_history = get_chat_history(st.session_state, MAX_HISTORY_TURNS)
    messages = build_messages(system_prompt, chat_history[:-1])  # 最后一条是刚加入的 user

    # 调用 LLM 并流式输出
    with st.chat_message("assistant"):
        try:
            stream = chat_completion(messages, stream=True)
            response = st.write_stream(
                chunk.choices[0].delta.content
                for chunk in stream
                if chunk.choices[0].delta.content
            )
            # 保存助手回复
            add_message(st.session_state, "assistant", response)
        except Exception as e:
            error_msg = f"❌ 请求失败：{e}\n\n请检查：\n1. `.env` 中的 `LLM_API_KEY` 是否正确\n2. `LLM_BASE_URL` 是否可访问\n3. 网络是否正常"
            st.error(error_msg)
            # 撤回刚才添加的用户消息
            if st.session_state.messages and st.session_state.messages[-1]["role"] == "user":
                st.session_state.messages.pop()
