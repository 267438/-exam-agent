# 实战剧场功能完成度审查

日期：2026-10-12。范围：当前工作区的正式前后端、内容包、迁移与回归；不以静态 HTML 原型作为正式功能的验收证据。

结论：**一期主流程已落地，本机数据库迁移已生效，但仍有 5 项需处理，暂不能标记为全部完成。** AI 追问、第二个案例、按幕分支复玩属于阶段 C 的明确后续范围。

本次只审查与记录，没有修改业务代码。

## 发现（按严重性排序）

### F1 / P1：局域网 HTTP 下所有带请求编号的写操作失败

位置：`frontend/lib/theaterDrafts.ts:48`。

`newRequestId()` 直接调用 `crypto.randomUUID()`。项目明确支持内网 HTTP 部署，而普通 HTTP 的非 localhost 页面不提供此方法。用户可以进入一局，点击提交行动、推进、完成交接或保存提示/证据记录时会在发送请求前抛错。请求中的业务鉴权与后端正常也无法弥补这个兼容缺口。

复现：用 Chrome 打开受路由拦截的非 localhost HTTP 页面，没有外网请求；运行环境返回 `secureContext=false`、`typeof crypto.randomUUID="undefined"`。该页面仅用于验证浏览器能力，并未登录应用。

建议：保留 UUID 首选路径，同时使用普通 HTTP 可用的随机字节方案生成符合契约的编号；这些编号用于幂等，不用来代替权限验证。补 localhost、HTTPS、内网 HTTP 三类验证。

### F2 / P2：响应丢失后的重试丢掉幂等编号，推进后无法在当前页面恢复

位置：`frontend/components/theater/Investigation.tsx:119`；`backend/app/services/theater_service.py:168`。

前端 `fail()` 对网络失败清空 `requestRef`。若服务端已提交推进但客户端未收到响应，再次点击会带一个新编号和旧 revision。后端先检查当前幕有没有 decision，再检查 revision，故新幕未作答时返回 `not_ready`，不是前端有恢复入口的 `revision_conflict`。用户仍停在旧幕，只能手动重载页面；跨标签页在另一页已推进到未作答幕时也有同类问题。

合成 PostgreSQL 复现：第一幕提交后推进成功，模拟丢弃响应；以新请求编号与旧 revision 重试。输出 `server=s2; retry-new-id=not_ready`。

建议：网络结果不确定时保留原编号和原 payload，重试同一请求；未确定保存结果前避免变更该请求。服务端在处理旧版本请求时先返回可恢复的版本冲突；必要时拉取当前状态再决定下一步。当前测试只覆盖同编号重试，没有覆盖实际前端的编号重置路径。

### F3 / P2：证据和提示的迟到响应可覆盖较新的行动/幕状态

位置：`frontend/components/theater/Investigation.tsx:204`、`:228`。

证据/提示 POST 会返回整个 run，前端直接 `setRun(next)`。这两类请求不受 `sending` 排他控制，也没有 revision 或请求先后检查。用户展开提示后立即提交行动，提交返回 revision 2 后，迟到的提示返回 revision 1，前端会重新显示未提交选项、隐藏已经保存的后果；跨幕时还会回到旧幕。后端记录没有回退，但当前页面被旧响应覆盖。

复现：对真实 TSX 转译后的组件使用隔离 hook/service 桩，控制两个 Promise 的完成顺序。提交响应后为 `revision=2; submitted=true`；延迟提示响应到达后变为 `revision=1; submitted=false`。这是组件状态的定点复现，不冒充完整浏览器端到端测试。

建议：统一接收服务器状态，丢弃落后于当前 revision 或当前 run 的响应；同 revision 的已读/提示状态可以合并或重新拉取。补“展开提示/查看证据后立即提交或推进”的乱序响应验证。

### F4 / P2：看过后续证据后放弃再开，被标为首次作答

位置：`backend/app/services/theater_service.py:103`。

普通开始仅查询 `latest_completed()` 决定 parent_run_id。用户已经进入第三幕、看到 E01–E05 后放弃，这条记录不在 completed 内。重新进入同一案例得到 `replay=false`、`replay_note=null`，与“已见后续证据，不能作为独立首答”的约定不符。

合成 PostgreSQL 复现：推进到第三幕后放弃再开始，输出 `exposed_evidence=E01,E02,E03,E04,E05`；新局 `replay=False; replay_note=None`。

建议：曝光判据覆盖已有 active/abandoned/completed 历史，或明确记录已曝光场景/证据；整局重开保留原始历史并提示已有曝光。未曾看到案例实质内容的开始请求可以单独判定。

### F5 / P2：提示使用已入库，却未进入复盘，辅助作答不能辨认

位置：`backend/app/services/theater_content.py:498`；`frontend/components/theater/RecapView.tsx:118`。

`project_run()` 会读取 hint_used，但 `project_recap()` 的 trail 只有选项、说明、新证据和后果，遗漏提示使用字段，前端也没有展示。开启提示并完成一局后，复盘与未使用提示的局无法区分。任务完成、辅助作答与独立作答应保持不同含义。

合成 PostgreSQL 复现：第一幕记录 hint_used 后完成，复盘 trail 各项均没有 hint_used。现有回归没有检查这项输出。

建议：复盘按幕返回并显示提示使用情况；可同时区分用户真正打开的证据和系统已解锁的证据。字段以真实事件推导，不由客户端声明。

## 完成度对照

| 能力 | 状态与证据 |
|---|---|
| 剧场大厅、现场、复盘、我的复盘、旧 `/chat` 跳转 | 正式页面与导航已实现 |
| 首个固定案例、内容结构校验与发布哈希 | 已实现；现有内容包通过正式后端回归 |
| 三幕有限分支、27 组合路径与两类结局 | 合成 PostgreSQL 回归通过 |
| 对局/事件持久化、属主过滤、active 唯一约束 | 模型、迁移、repository、API 已实现；现有隔离测试通过 |
| 本机数据库 schema | 只读查询为 `20261012_0001`，本机已迁移；不推断其他部署环境 |
| 服务端同请求重试、旧 revision 冲突 | 现有后端测试通过；实际前端网络恢复仍有 F2/F3 |
| 暂离、草稿、续做、放弃、整局重玩 | 有实现；曝光标识与复盘仍有 F4/F5 |
| 现有风格、档案装饰、动态开关、减少动态 | 有正式组件和 CSS；未做正式应用的全宽度浏览器验收 |
| 课程/错题/今日待办不被剧场完成改写，GET 只读、不调用模型 | 已有定点后端回归通过 |
| AI 角色追问、第二案例、按幕分支复玩 | 明确延期，属于阶段 C，不是首版漏做 |

## 本次验证

1. 从 `backend/` 执行 `..\.venv\Scripts\python.exe tests/test_theater.py`，退出码 **0**：6 项测试通过，包含 27 路径、属主隔离、GET 只读、同请求重试、前置与坏内容包。
2. 从 `frontend/` 用 bundled Node 执行 `node_modules/typescript/bin/tsc --noEmit`，退出码 **0**：全前端类型检查通过。
3. 同目录执行 `node_modules/eslint/bin/eslint.js components/theater lib/theaterDrafts.ts services/theaterService.ts types/theater.ts app/theater`，退出码 **0**：剧场范围 lint 通过。
4. Chrome 非 localhost HTTP 浏览器能力探针，退出码 **0**：确认 UUID 方法不可用，复现 F1 的必要触发条件。
5. `python -` 通过 stdin 运行业务 fixture 定点探针，退出码 **0**：在唯一临时 PostgreSQL 库中复现 F2/F4/F5；测试库和临时角色自动清理。
6. `node -` 通过 stdin 运行 TSX 组件乱序响应探针，退出码 **0**：真实组件的状态覆盖路径复现 F3。
7. 使用应用连接只读查询 `SELECT version_num FROM alembic_version`，退出码 **0**：仅输出 schema HEAD，不读用户记录、不执行 DDL/DML。

初次 PostgreSQL 运行受沙箱本机 TCP 限制，使用经自动审批通过的权限重试成功；没有回落到真实账号库进行回归。

未运行全仓质量门、生产构建及正式页面/BFF浏览器端到端，未测试真实账号的学习数据。原型目录已有的 15 个布局检查和 7 张截图只针对静态原型，不能替代正式页面验收。设计文档首行已更新为阶段 B 落地，但末尾仍保留“本轮只交付原型”的旧状态，应在完成修复和正式验收后同步收口。

## 完成条件

先处理 F1–F5，并针对 HTTP 能力、响应丢失/乱序、已曝光重开及提示复盘补回归；再完成正式页面五档宽度、键盘、草稿恢复和 BFF 鉴权验收。届时可以将一期标记为完成；阶段 C 继续作为后续范围。
