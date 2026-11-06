# 学习小助手

按天学完一门课的个人学习工作台。公开课打开就能学，也可以用一个主题再开一门自建课。考公资料分析是可选专项，实战剧场是固定案例的练习旁路。

浏览器访问 [http://localhost:3000](http://localhost:3000)。前端是 Next.js，后端是 FastAPI，数据在本机 PostgreSQL。

## 能做什么

| 入口 | 作用 |
|---|---|
| 首页 | 只读汇总今天要继续的课、到期错题和复习 |
| 公开课 | 已写好的课。现有「大模型 Agent」（25 天）和「Java 基础」（12 天） |
| 自建课 | 按主题生成大纲、讲义和当天小测；答对 2/3 进入下一天 |
| 考公专项 | 河南省考资料分析：诊断、周计划、固定判分和可选资料 |
| 实战剧场 | 固定案例的保存、续做和规则复盘，不调用模型 |
| 错题复盘 | 公开课、自建课和考公练习里记下来的错题 |
| `/showcase` | 免登录的大屏轮播，不请求接口 |

账号之间的学习进度、错题、复习和私有课程互相隔离。浏览器只通过同源的 `/api/proxy/*` 访问后端，登录态放在 httpOnly Cookie 里。

## 技术栈

| 层 | 选型 |
|---|---|
| 前端 | Next.js 16（App Router）+ React 19 + TypeScript + Tailwind CSS 4 |
| 后端 | FastAPI + Pydantic v2 + SQLAlchemy 2 + OpenAI SDK |
| 数据库 | PostgreSQL 17，结构由 Alembic 管理 |
| 检索 | 自研 BM25（中文 bigram），不外发语料做向量索引 |
| 模型 | 兼容 OpenAI 协议的接口，本机默认 DeepSeek |

编排是自研的，不使用 LangChain / LangGraph。页面不直接调用模型 SDK。

## 目录

```text
exam-agent/
├── backend/          FastAPI 应用、Alembic、脚本和测试
├── frontend/         Next.js 前端
├── docs/
│   ├── ai-learning/      公开课运行时笔记（程序只读）
│   ├── public-courses/   既定公开课原文
│   └── postgresql-local.md
├── start.bat         Windows 一键启动
├── AGENTS.md         开发约定与命令
└── CHANGELOG.md      当前能力、约束和决策索引
```

## 本地启动

日常在 Windows 上双击仓库根目录的 `start.bat`，或在终端执行它。脚本会检查环境和数据库版本，再分别打开后端（8000）和前端（3000），就绪后打开浏览器。

```bat
start.bat
```

请用 `localhost` 打开页面。设 `EXAM_AGENT_NO_BROWSER=1` 可以不自动打开浏览器。停止时关闭弹出的两个窗口，或在窗口里按 Ctrl+C。

依赖：

- Python 3.12，仓库根目录虚拟环境 `.venv`
- Node.js 22
- Docker Desktop（Linux 容器），PostgreSQL 只监听 `127.0.0.1:5432`
- 已填写且被 Git 忽略的 `backend/.env`、`frontend/.env.local`

后端依赖装在虚拟环境里：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

前端依赖在 `frontend/` 安装。本机如果 `npm` 会间接触发被策略拦住的 `wsl.exe`，用本机 `node.exe` 调用对应二进制，见 `AGENTS.md`。

## 第一次准备数据库

空机器不要只用 `start.bat`。先准备 Docker 和两份本地配置，再由迁移账号执行 `alembic upgrade head`，并创建只有 DML 权限的应用账号 `exam_agent_app`。应用启动只校验 Alembic 版本，不会自动建表。

完整顺序、角色授权和从另一台机器搬数据的步骤见：

- [本地 PostgreSQL 运维](docs/postgresql-local.md)
- [另一台机器的迁移操作](docs/postgresql-migration-other-machine.md)

配置从示例复制后填写，不要提交：

| 文件 | 来源 | 用途 |
|---|---|---|
| `backend/.env` | `backend/.env.example` | 数据库、模型、`AUTH_SECRET_KEY` |
| `frontend/.env.local` | `frontend/.env.example` | 同值的 `AUTH_SECRET_KEY`，以及后端地址 |
| `.env.postgresql.local` | `.env.postgresql.example` | Docker 初始化数据库口令 |

`AUTH_SECRET_KEY` 两边必须相同，否则后端拒绝启动，或出现「登录成功但仍未登录」。内网 HTTP 部署把 `SESSION_COOKIE_SECURE=false`。生成方式：

```powershell
python -c "import secrets;print(secrets.token_urlsafe(48))"
```

`REVIEW_LLM_BASE_URL`、`REVIEW_LLM_API_KEY`、`REVIEW_LLM_MODEL_NAME` 可选。留空则不显示「AI 审查」，后端仍能启动。填写时使用另一家模型，不要复用 `LLM_*`。

## 检查

不启动服务的本地质量门：

```powershell
powershell -ExecutionPolicy Bypass -File scripts/verify.ps1
```

前端也可以在 `frontend/` 执行 `npm run check`。数据库回归使用临时 PostgreSQL 库，不碰真实账号库。

## 继续阅读

- 当前能力和架构约束：[CHANGELOG.md](CHANGELOG.md) 第一、二、四节
- 开发命令和改动纪律：[AGENTS.md](AGENTS.md)
- 给编码代理的短指引：[CLAUDE.md](CLAUDE.md)
