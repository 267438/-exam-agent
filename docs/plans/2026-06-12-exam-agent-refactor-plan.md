# 前后端分离考公 Agent 重构实施计划

> **实施状态：** 已落地。任务 1–8 完成于前后端分离阶段；任务 9 于 CHG-053 选择「删除旧入口」，旧 Streamlit 单体已移出仓库（git 历史可查）。下文保留当时的计划。

> **目标：** 将当前基于 Streamlit 的单体考公 Agent，重构为基于 Next.js + FastAPI 的前后端分离架构，并采用“FastAPI + OpenAI SDK + 自研 Agent 编排”的稳定可控后端 AI 方案。

**架构：** 前端独立为 Next.js 应用，负责聊天、计划、错题、资料等页面展示与交互；后端独立为 FastAPI 应用，负责 API、Agent 调度、Prompt 组装、LLM 调用、记忆与存储访问。第一阶段优先迁移聊天主链路与模块路由，保留当前核心 Prompt 能力，再逐步接入用户档案、错题本、学习计划与资料检索。

**技术栈：** Next.js、TypeScript、Tailwind CSS、FastAPI、Pydantic、OpenAI Python SDK、SQLite（前期）/ PostgreSQL（后期）

---

## 一、重构范围与原则

### 范围
- 将现有单体项目拆分为 `frontend/` 与 `backend/`
- 后端采用 FastAPI 作为统一 API 入口
- AI 层采用自研 Agent 编排，不引入重型 Agent 框架作为核心骨架
- 第一阶段仅迁移“聊天 + 模块切换 + Prompt 路由 + 会话上下文”主流程
- 第二阶段再接入用户档案、错题本、学习计划、资料总结等能力

### 原则
- 保留当前已验证的 Prompt 资产，避免推倒重来
- UI 与业务编排彻底解耦，页面层不直接操作 Prompt/LLM
- 先做可运行最小闭环，再逐步扩展记忆与知识库
- 数据存储先轻量后增强：先 SQLite，后 PostgreSQL/Redis/pgvector

---

## 二、目标目录结构

### 后端目录
```text
backend/
├── app/
│   ├── api/
│   │   ├── chat.py
│   │   ├── plan.py
│   │   ├── review.py
│   │   └── material.py
│   ├── agents/
│   │   ├── base_agent.py
│   │   ├── orchestrator_agent.py
│   │   ├── practice_agent.py
│   │   ├── essay_agent.py
│   │   ├── planning_agent.py
│   │   ├── review_agent.py
│   │   └── material_agent.py
│   ├── prompts/
│   │   ├── common_prompt.py
│   │   ├── practice_prompt.py
│   │   ├── essay_prompt.py
│   │   ├── planning_prompt.py
│   │   ├── review_prompt.py
│   │   └── material_prompt.py
│   ├── services/
│   │   ├── llm_service.py
│   │   ├── router_service.py
│   │   ├── prompt_service.py
│   │   ├── profile_service.py
│   │   ├── plan_service.py
│   │   ├── review_service.py
│   │   └── material_service.py
│   ├── memory/
│   │   ├── session_memory.py
│   │   ├── profile_memory.py
│   │   └── study_memory.py
│   ├── repositories/
│   │   ├── profile_repository.py
│   │   ├── wrong_question_repository.py
│   │   ├── study_plan_repository.py
│   │   └── material_repository.py
│   ├── schemas/
│   │   ├── chat_schema.py
│   │   ├── profile_schema.py
│   │   ├── plan_schema.py
│   │   └── review_schema.py
│   ├── core/
│   │   ├── config.py
│   │   └── database.py
│   └── main.py
├── tests/
├── requirements.txt
└── .env
```

### 前端目录
```text
frontend/
├── src/
│   ├── app/
│   │   ├── chat/
│   │   ├── plans/
│   │   ├── review/
│   │   ├── materials/
│   │   └── dashboard/
│   ├── components/
│   ├── services/
│   ├── stores/
│   ├── types/
│   └── utils/
├── public/
└── package.json
```

---

## 三、现有文件迁移映射

### 需要参考的现有文件
- `app.py`
- `prompts/system_prompt.py`
- `services/llm_service.py`
- `memory/session_memory.py`
- `utils/config.py`
- `.env.example`
- `requirements.txt`

### 迁移建议
- `app.py`：不再作为正式产品入口，保留为原型参考或迁移后下线
- `prompts/system_prompt.py`：拆分为后端 `app/prompts/` 下多个 Prompt 文件
- `services/llm_service.py`：迁移到后端 `app/services/llm_service.py`
- `memory/session_memory.py`：迁移到后端 `app/memory/session_memory.py`
- `utils/config.py`：拆分为后端 `app/core/config.py`
- `.env.example`：拆分为前后端各自的环境变量模板

---

## 四、阶段化实施任务

### 任务 1：建立新工程骨架

**文件：**
- 创建：`frontend/`
- 创建：`backend/`
- 创建：`backend/app/main.py`
- 创建：`backend/app/core/config.py`
- 创建：`backend/app/core/database.py`
- 创建：`frontend/package.json`
- 创建：`backend/requirements.txt`
- 创建：`frontend/.env.example`
- 创建：`backend/.env.example`

- [ ] **步骤 1：创建前后端根目录**

将当前单体目录演进为双应用结构，保留旧文件作为迁移参考，不立即删除：

```text
exam-agent/
├── frontend/
├── backend/
├── app.py                  # 迁移期保留
├── prompts/
├── services/
├── memory/
└── utils/
```

- [ ] **步骤 2：初始化后端 FastAPI 入口**

在 `backend/app/main.py` 中定义最小应用入口：

```python
from fastapi import FastAPI


def create_app() -> FastAPI:
    """创建 FastAPI 应用实例。"""
    app = FastAPI(title="Exam Agent API")
    return app


app = create_app()
```

- [ ] **步骤 3：初始化前端 Next.js 工程**

前端工程至少包含：
- TypeScript
- App Router
- Tailwind CSS
- 环境变量占位

- [ ] **步骤 4：验证工程骨架可启动**

运行：
```bash
# 后端
uvicorn app.main:app --reload
```
预期：后端本地启动成功，默认文档可访问。

运行：
```bash
# 前端
npm run dev
```
预期：前端首页可访问。

---

### 任务 2：迁移配置与模型调用能力

**文件：**
- 参考：`utils/config.py`
- 参考：`services/llm_service.py`
- 创建：`backend/app/core/config.py`
- 创建：`backend/app/services/llm_service.py`
- 创建：`backend/app/schemas/chat_schema.py`

- [ ] **步骤 1：迁移环境变量配置**

将现有配置项迁移到后端配置模块，至少包含：
- `LLM_API_KEY`
- `LLM_BASE_URL`
- `LLM_MODEL_NAME`
- `APP_ENV`
- `DATABASE_URL`

建议在 `backend/app/core/config.py` 中定义统一配置对象。

- [ ] **步骤 2：迁移 LLM 服务封装**

基于现有 `services/llm_service.py` 重构为后端服务层：

```python
class LLMService:
    """大模型调用服务。"""

    def chat_completion(self, messages: list[dict], stream: bool = False):
        """执行对话补全请求。"""
        ...
```

要求：
- 页面层不再直接接触 SDK
- 支持非流式返回
- 预留后续流式 SSE 输出能力

- [ ] **步骤 3：定义聊天请求/响应模型**

在 `backend/app/schemas/chat_schema.py` 中定义：
- 聊天消息结构
- 聊天请求体
- 聊天响应体
- 模块类型枚举

- [ ] **步骤 4：验证配置与 SDK 调用链路**

验证点：
- 配置读取正常
- `LLMService` 能成功实例化
- 请求数据结构可被 Pydantic 正确校验

---

### 任务 3：拆分 Prompt 体系

**文件：**
- 参考：`prompts/system_prompt.py`
- 创建：`backend/app/prompts/common_prompt.py`
- 创建：`backend/app/prompts/practice_prompt.py`
- 创建：`backend/app/prompts/essay_prompt.py`
- 创建：`backend/app/prompts/planning_prompt.py`
- 创建：`backend/app/prompts/review_prompt.py`
- 创建：`backend/app/prompts/material_prompt.py`
- 创建：`backend/app/services/prompt_service.py`

- [ ] **步骤 1：拆出全局公共 Prompt**

把当前系统提示词中的共性部分沉淀为 `common_prompt.py`，例如：
- Agent 身份
- 统一回答原则
- 风格要求
- 边界约束

- [ ] **步骤 2：拆出专项 Prompt**

将现有模块化内容按职责拆分：
- 行测 → `practice_prompt.py`
- 申论 → `essay_prompt.py`
- 学习计划 → `planning_prompt.py`
- 错题复盘 → `review_prompt.py`
- 资料总结 → `material_prompt.py`

- [ ] **步骤 3：实现 Prompt 组装服务**

在 `prompt_service.py` 中统一拼装：

```python
def build_system_prompt(module: str, stage: str | None = None) -> str:
    """根据模块与阶段构建最终系统提示词。"""
    ...
```

要求：
- 支持按模块拼接
- 支持后续加入阶段指令
- 不让 API 层直接操作 Prompt 细节

- [ ] **步骤 4：验证拆分后输出一致性**

验证点：
- 原有“通用/行测/申论/错题复盘/学习计划/资料总结”能力仍可表达
- 新 Prompt 结构比原单文件更清晰

---

### 任务 4：实现自研 Agent 调度层

**文件：**
- 创建：`backend/app/agents/base_agent.py`
- 创建：`backend/app/agents/orchestrator_agent.py`
- 创建：`backend/app/agents/practice_agent.py`
- 创建：`backend/app/agents/essay_agent.py`
- 创建：`backend/app/agents/planning_agent.py`
- 创建：`backend/app/agents/review_agent.py`
- 创建：`backend/app/agents/material_agent.py`
- 创建：`backend/app/services/router_service.py`

- [ ] **步骤 1：定义 Agent 基类接口**

在 `base_agent.py` 中定义统一行为接口，例如：

```python
class BaseAgent:
    """专项 Agent 基类。"""

    def run(self, user_input: str, context: dict) -> str:
        """执行专项任务并返回结果。"""
        raise NotImplementedError
```

- [ ] **步骤 2：实现专项 Agent 外壳**

每个专项 Agent 只负责：
- 使用对应 Prompt
- 调用 LLM 服务
- 返回结构化文本结果

第一阶段不要加入复杂工具调用。

- [ ] **步骤 3：实现 Orchestrator Agent**

`orchestrator_agent.py` 负责：
- 接收模块类型
- 根据模块选择专项 Agent
- 组织上下文
- 返回最终结果

- [ ] **步骤 4：实现路由服务**

在 `router_service.py` 中封装模块到 Agent 的映射，避免在 API 层写大量 if/else。

- [ ] **步骤 5：验证调度链路**

验证点：
- 通用模块可正确走默认 Agent
- 行测请求会路由到 practice agent
- 申论请求会路由到 essay agent
- API 层只调用 orchestrator，不直接调 LLM

---

### 任务 5：实现会话聊天 API

**文件：**
- 创建：`backend/app/api/chat.py`
- 创建：`backend/app/memory/session_memory.py`
- 修改：`backend/app/main.py`
- 参考：`memory/session_memory.py`

- [ ] **步骤 1：迁移会话消息结构**

保留当前短期会话记忆逻辑，但从 Streamlit `session_state` 改为后端可管理的会话模型。

建议第一阶段先支持：
- 前端显式传历史消息
- 后端只负责裁剪上下文

- [ ] **步骤 2：实现 `/api/chat` 接口**

接口职责：
- 接收模块、阶段、用户输入、历史消息
- 调用 orchestrator
- 返回助手回复

- [ ] **步骤 3：挂载路由**

在 `main.py` 注册聊天路由。

- [ ] **步骤 4：验证最小聊天闭环**

验证方式：
- 使用 Swagger 或 Postman 调用 `/api/chat`
- 提交一条“学习计划”请求
- 成功返回结构化文本结果

---

### 任务 6：搭建前端聊天页并接后端 API

**文件：**
- 创建：`frontend/src/app/chat/page.tsx`
- 创建：`frontend/src/components/chat/ChatWindow.tsx`
- 创建：`frontend/src/components/chat/MessageList.tsx`
- 创建：`frontend/src/components/chat/ChatInput.tsx`
- 创建：`frontend/src/services/chatService.ts`
- 创建：`frontend/src/types/chat.ts`

- [ ] **步骤 1：实现基础聊天页面**

页面至少包含：
- 备考阶段选择
- 对话模块选择
- 聊天消息列表
- 输入框
- 发送按钮
- 加载状态

- [ ] **步骤 2：封装前端聊天请求服务**

在 `chatService.ts` 中调用后端 `/api/chat`。

- [ ] **步骤 3：管理前端会话状态**

前期可用 `useState` 或简单 store 保存消息列表，不必过早引入复杂状态管理。

- [ ] **步骤 4：验证前后端联调**

预期：
- 前端发送问题后能收到后端回复
- 模块切换可影响回复风格
- 页面不依赖 Streamlit

---

### 任务 7：补齐用户档案与业务扩展接口骨架

**文件：**
- 创建：`backend/app/api/plan.py`
- 创建：`backend/app/api/review.py`
- 创建：`backend/app/api/material.py`
- 创建：`backend/app/services/profile_service.py`
- 创建：`backend/app/services/plan_service.py`
- 创建：`backend/app/services/review_service.py`
- 创建：`backend/app/services/material_service.py`
- 创建：`backend/app/schemas/profile_schema.py`
- 创建：`backend/app/schemas/plan_schema.py`
- 创建：`backend/app/schemas/review_schema.py`

- [ ] **步骤 1：定义扩展接口骨架**

即使第一阶段不 fully implement，也应先定义：
- `/api/plan/generate`
- `/api/review/analyze`
- `/api/material/summarize`

- [ ] **步骤 2：拆分服务职责**

把“计划、复盘、资料”从聊天总接口中抽成独立业务服务，后续可单独演进。

- [ ] **步骤 3：验证接口边界清晰**

预期：
- 聊天接口负责通用对话
- 业务接口负责专项能力
- 后续前端页面可直接调用专项接口

---

### 任务 8：引入数据持久化最小方案

**文件：**
- 创建：`backend/app/core/database.py`
- 创建：`backend/app/repositories/profile_repository.py`
- 创建：`backend/app/repositories/wrong_question_repository.py`
- 创建：`backend/app/repositories/study_plan_repository.py`
- 创建：`backend/app/repositories/material_repository.py`

- [ ] **步骤 1：确定第一阶段数据库方案**

推荐：
- 本地开发：SQLite
- 表结构保持可迁移到 PostgreSQL

- [ ] **步骤 2：定义最小仓储层**

第一阶段最少支持：
- 用户档案读取/保存
- 学习计划保存
- 错题记录保存

- [ ] **步骤 3：验证仓储层不侵入 Agent 层**

要求：
- Agent 不直接操作数据库
- 统一通过 service/repository 访问数据

---

### 任务 9：下线旧 Streamlit 主入口（需用户确认）

**文件：**
- 修改：`app.py`
- 删除或归档：`prompts/`
- 删除或归档：`services/`
- 删除或归档：`memory/`
- 删除或归档：`utils/`

- [ ] **步骤 1：确认迁移完成后再处理旧代码**

这是敏感操作，必须等前后端新链路稳定后再执行。

- [ ] **步骤 2：选择处理方式**

可选方式：
1. 保留旧 Streamlit 版本作为 `legacy/streamlit-prototype/`
2. 删除旧入口，仅保留新架构

- [ ] **步骤 3：验证无残留依赖**

预期：
- 新前端不依赖 Streamlit
- 新后端不依赖旧单体目录

---

## 五、接口草案

### 1. 聊天接口
```http
POST /api/chat
```

请求体示例：
```json
{
  "module": "学习计划",
  "stage": "基础学习",
  "message": "帮我制定 7 天学习计划",
  "history": [
    {"role": "user", "content": "我在准备省考"}
  ]
}
```

响应体示例：
```json
{
  "reply": "【阶段目标】...",
  "module": "学习计划"
}
```

### 2. 学习计划接口
```http
POST /api/plan/generate
```

### 3. 错题复盘接口
```http
POST /api/review/analyze
```

### 4. 资料总结接口
```http
POST /api/material/summarize
```

---

## 六、验证顺序

### 第一轮验证
- FastAPI 能启动
- Next.js 能启动
- `/api/chat` 可调用
- Prompt 路由有效

### 第二轮验证
- 前端聊天页联调成功
- 模块切换生效
- 错误提示正常显示

### 第三轮验证
- 用户档案可保存
- 学习计划可保存
- 错题记录可保存

---

## 七、风险与控制

### 风险 1：一次性重构过大
控制：分阶段迁移，旧 Streamlit 暂时保留。

### 风险 2：Prompt 拆分后效果波动
控制：先做结构拆分，不改变核心提示词语义。

### 风险 3：过早引入复杂 AI 框架
控制：坚持 FastAPI + OpenAI SDK + 自研 Agent 编排。

### 风险 4：前后端同时重构导致难以排错
控制：优先打通后端 `/api/chat`，再接前端页面。

---

## 八、建议执行顺序

建议按以下顺序实施：
1. 新建 `backend/` 并迁移配置、LLM、Prompt
2. 实现 Orchestrator 与 `/api/chat`
3. 新建 `frontend/` 并完成聊天页
4. 前后端联调
5. 接入计划/错题/资料接口
6. 接入持久化
7. 确认稳定后再处理旧 Streamlit 代码

---

## 九、实施完成标准

满足以下条件视为第一阶段重构完成：
- 前端已独立运行，不依赖 Streamlit
- 后端已独立运行，不依赖页面层
- `/api/chat` 可以完成模块化对话
- Prompt 已拆分为公共层 + 模块层
- Agent 调度已从 UI 层剥离
- 旧项目代码仅作为迁移参考，不再承担主流程

---

## 十、后续增强方向

第一阶段完成后，再做：
- SSE / WebSocket 流式输出
- 登录与用户体系
- 错题本管理页
- 学习看板
- 资料上传与 RAG
- PostgreSQL + pgvector
- Redis 会话缓存
