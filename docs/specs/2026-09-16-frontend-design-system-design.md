# 前端设计系统（视觉统一）设计文档

- **日期**：2026-09-16
- **状态**：已与用户逐节确认
- **范围**：`frontend/` 全部页面；后端零改动

## 一、背景与问题

前端功能健康（64 个 ts/tsx 文件、最大 393 行、逻辑清晰），但视觉层缺乏系统性：

1. **设计 token 缺失**：`globals.css` 仅定义 2 个颜色变量；`text-gray-*` 散落 314 处、
   `border-gray-*` 134 处、`rounded-*` 194 处混用、`font-*` 字重 118 处。
2. **无 UI 原语**：`<button>` 在 20+ 文件出现 50+ 次，每处手写完整 className；
   共享组件仅 ConfirmModal 一个。
3. **暗色模式半成品陷阱**：`globals.css` 的 `prefers-color-scheme: dark` 媒体查询
   会把背景变黑，但全项目 `dark:` 适配为 0 处——系统暗色用户会看到黑底混浅色组件。
4. **字体矛盾**：body 实际用 Arial，`--font-sans` 却指向 Geist。
5. **无全局导航**：页面间导航只靠 CHG-030 加的「返回首页」链接。

## 二、已确认的关键决策

| 决策点 | 结论 |
|---|---|
| 视觉风格 | 清爽学习工具风（Notion / 多邻国式：白底、柔和圆角、克制用色、大留白、内容优先） |
| 暗色模式 | 本期纯浅色；删除暗色媒体查询陷阱，将来做暗色时再系统化加 token |
| 落地范围 | token + 原语 + 全量替换 + 页面骨架重设计（全局导航） |
| 技术路线 | 手写零依赖原语（延续 D15「零第三方运行时依赖」传统，shadcn/ui 方案被否决） |
| 骨架形态 | 全局顶栏 AppShell（左侧全局导航因与 /ai-learning 左侧提问栏冲突被否决） |

## 三、页面骨架（AppShell + 全局顶栏）

### 3.1 组件结构

```
components/layout/
├── AppShell.tsx      # 客户端组件：顶栏 + 内容区，standard / immersive 两种模式
└── TopNav.tsx        # 顶栏本体（独立文件；AppShell 负责模式判断与内容区骨架）
```

### 3.2 两种模式

| 模式 | 内容区结构 | 适用页面 |
|---|---|---|
| `standard` | 顶栏 + `<main class="mx-auto max-w-5xl px-4 py-8">` 居中容器 | 首页、错题本（列表/详情）、课程列表、新建课程、对话页 |
| `immersive` | 顶栏 + `<main class="flex-1 min-h-0">` 全屏填充 | /ai-learning、/courses/[id] 两个看板 |

### 3.3 顶栏规范

- 高度 `h-14`（56px），sticky 顶部，白底 + 底部细边框（`border-b border-gray-200`）。
- 左：Logo「考公智能体」。
- 中：主导航——首页 / 大模型学习 / 自定义课程 / 错题本 / 智能对话；
  用 `usePathname` 高亮当前项。
- 右：用户名 + 退出按钮（整合现有 LogoutButton 逻辑）。

### 3.4 挂接方式（改动最小）

AppShell 包在根 `app/layout.tsx` 的 body 内；AppShell 内部用 `usePathname` 判断
`/login`、`/register` 时直接渲染 children（不挪目录、不动路由组）。
根 layout 仍是 Server Component（保持 metadata 导出能力，符合 D11）。

### 3.5 D17 双轴保护（最关键约束）

AppShell immersive 模式骨架：

```tsx
{/* 外层占满视口高度，顶栏固定 56px 不参与滚动 */}
<div className="flex h-screen flex-col">
  <header className="h-14 shrink-0" />
  <main className="flex min-h-0 flex-1">{children}</main>
</div>
```

看板组件（AiLearningBoard / CourseBoard）只把根容器 `h-screen` 改为 `h-full`；
`aside + main overflow-y-auto` 的双轴结构**一行不动**，提问侧栏依然常驻。
符合 D17「纯 CSS 高度分配、无 fixed/sticky 副作用」的既有机制。

### 3.6 登录 / 注册页

不进 AppShell；居中卡片布局，保留现有表单逻辑，仅替换为原语。

## 四、设计 Token（Tailwind v4 `@theme` 实现）

### 4.1 色板

| Token | 值 | 用途 |
|---|---|---|
| `primary` | blue-600 `#2563eb` | 主 CTA、选中态、链接 |
| `primary-hover` | blue-700 | 交互反馈 |
| `primary-subtle` | blue-50 | 选中项底色、轻量强调 |
| `text-primary` | gray-900 | 正文主字色（题干等） |
| `text-secondary` | gray-600 | 次要说明 |
| `text-muted` | gray-400 | 占位、meta 信息 |
| `bg-page` / `bg-surface` / `bg-subtle` | white / white+边框 / gray-50 | 页面 / 卡片 / 横幅代码块三层背景 |
| `success` / `warning` / `danger` | green-600 / amber-500 / red-600 | 判分正确 / 待注意 / 判分错误（只用于语义反馈） |

色彩纪律（CHG-031 已建立，升格为规范）：
- 蓝只给主 CTA 与选中态；
- 绿/红/琥珀只给判分与状态反馈；
- 提示类横幅一律中性灰。

### 4.2 其余维度

| 维度 | 规范 |
|---|---|
| 圆角 | 三档：`rounded-md`（按钮/输入）、`rounded-lg`（卡片/面板/横幅）、`rounded-full`（Badge） |
| 字重 | 400 正文 / 500 按钮表头 / 600 标题；禁用 700+ |
| 字号 | 页标题 `text-2xl` → 区块标题 `text-lg` → 正文 `text-[15px] leading-7` → 辅助 `text-sm` → meta `text-xs` |
| 阴影 | 内容分层用边框不用阴影；`shadow-sm` 只给浮层（弹窗、下拉） |
| 字体 | 统一 Geist Sans（`--font-sans` 生效），删除 body 的 Arial |

### 4.3 暗色陷阱清除

删除 `globals.css` 中 `@media (prefers-color-scheme: dark)` 块，
从机制上消除黑底混浅色组件的破碎界面。

### 4.4 实现方式

全部在 `globals.css` 的 `@theme` 块定义（Tailwind v4 原生语法），
得到 `bg-primary`、`text-secondary`、`rounded-lg` 等语义类；
组件代码中不再出现裸色号（`text-gray-500` 等）。

## 五、UI 原语清单（`components/ui/`，手写零依赖）

| 原语 | API 草案 | 替代的现状 |
|---|---|---|
| `Button` | `variant: primary \| secondary \| ghost \| danger` × `size: sm \| md` + `loading`（转圈+禁用） | 20+ 文件 50+ 处手写按钮；CHG-031「实心主按钮 / ghost 降权」语义内置 |
| `Card` | 容器 + 可选 `title` + `actions` 三段式 | 首页模块卡、课程卡、错题卡 |
| `Badge` | `tone: neutral \| blue \| green \| red \| amber` | Day/课程状态、通过与否的散落 span |
| `Banner` | `tone: neutral \| info \| success \| danger` | CHG-031 整顿过的横幅语义化 |
| `Input` / `Textarea` / `FieldError` | 统一边框 / focus（primary ring）/ disabled | 登录、注册、新建课程、提问侧栏表单 |
| `PageHeader` | `title` + `description` + `actions` | standard 模式页的页头 |
| `Spinner` | 尺寸可选 | 散落的 `animate-spin` |
| `ConfirmModal` | 复用现有组件，样式对齐 token | 已有，仅微调 |
| `HomeLink` | **废弃**（顶栏导航替代） | CHG-030 引入，职责被顶栏吸收 |

不做的（YAGNI）：Select / DatePicker / Toast / Popover 等当前无真实需求的原语；
顶栏用户区不做下拉菜单（用户名 + 退出按钮平铺）。

所有原语要求：
- 纯 className 派发，不写独立 CSS 文件；
- disabled / focus-visible 等状态在原语内一次做对；
- 每处中文注释说明 props 与用途。

## 六、迁移策略（四步渐进，每步独立可验证）

| 步 | 内容 | 验证 |
|---|---|---|
| 1 | globals.css token 落地 + `components/ui/` 原语（不动任何现有页面） | `tsc --noEmit` + `next build` |
| 2 | AppShell 接入根 layout；看板页 `h-screen`→`h-full` | tsc/build + D17 回归走查（提问侧栏不随正文滚走、阅读门禁进度条正常） |
| 3 | 逐页替换原语：登录注册 → 首页 → 课程列表/新建 → 错题本 → 对话 → 两个看板内部面板 | 每页 tsc/build；判分红绿反馈、确认弹框走查 |
| 4 | 清理：删 HomeLink、清残留裸色号 | 全局 grep 无旧类残留（Markdown 代码高亮等特例允许） |

每步收尾命令（本机 npm shim 不可用，直接调二进制）：

```bash
cd frontend
node ./node_modules/typescript/bin/tsc --noEmit
node ./node_modules/next/dist/bin/next build
node scripts/test-markdown-blocks.mjs
```

## 七、风险与回滚

| 风险 | 应对 |
|---|---|
| D17 双轴被破坏（最高风险） | immersive 模式只改外层容器高度，双轴结构零改动；步 2 单独走查 /ai-learning 滚动行为 |
| Next.js 16 破坏性变更 | AppShell 只用 `usePathname`（现有代码已有先例）；实施前读 `node_modules/next/dist/docs/` 对应指南 |
| ReadingGate 滚动监听 | 其设计不依赖具体滚动容器（document 捕获阶段），低风险；步 2 验证 |
| 视觉回归无截图基线 | 逐页人工走查清单：登录 / 首页 / 看板 / 判分 / 弹框 / 横幅六场景 |
| 工作量集中 | 约 30+ 文件改 className，但全是样式级、逻辑零改动，可分批提交 |

回滚策略：四步各自独立提交；任一步出问题只回滚该步，
不影响已收敛的 token 与原语。

## 八、边界（本期不做）

- 后端任何改动；
- 暗色模式（token 双套定义）；
- 组件库 / 状态管理 / 数据请求库引入；
- /ai-learning 与 /courses/[id] 看板的内部信息架构重排（只换皮不动结构）；
- 移动端专项适配（保持现有响应式水平，不做增强）。
