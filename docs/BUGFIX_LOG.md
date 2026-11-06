# Bug 修复记录

> **维护规则：** 每次修复 Bug 后，必须在本文件追加一条记录（倒序，最新在最上）。
> 记录必须包含：问题现象、排查过程（关键证据/日志）、根因、修复方案（具体文件与方法）、
> 验证结果、遗留事项。目的是后续再遇到类似问题可快速复查与回溯。

## 记录模板

```markdown
### YYYY-MM-DD <一句话标题>
- **现象：**
- **排查：**
- **根因：**
- **修复：**
- **验证：**
- **遗留：**
```

---

### 2026-11-06 公开课复习接口失败导致学习正文整页空白

- **现象：** 真实浏览器打开 `/public-courses/agent-learning` 时，移动端只剩错误横幅，桌面端正文也为空，无法阅读已可用的讲义。
- **排查：** 浏览器网络记录显示 `GET /api/proxy/ai-learning/progress` 返回 200，而 `GET /api/proxy/ai-learning/review/due` 返回 503；随后刷新时复习接口曾恢复 200。两个请求由看板首屏的 `Promise.all` 绑定。
- **根因：** 任一请求失败都会进入同一个 `catch`，已成功的进度结果不会写入状态；正文又以 `progress` 为渲染前置，因此非核心的到期复习失败会拖垮整页。
- **修复：** `AiLearningBoard` 改用 `Promise.allSettled`，进度作为正文必需数据、复习作为可降级数据；复习失败时保留讲义和小测，显示明确横幅与重试，复习页签不再把未加载伪装成空列表。同时修正看板嵌套 `main`，保留原独立滚动轴。
- **验证：** `frontend` 执行 `npm run check`，exit 0；类型、Lint、既有前端回归和生产构建通过。真实浏览器用路由拦截单独中止复习请求后，讲义仍渲染、重试与降级提示存在；320/390px 无横向溢出，页面只有一个 `main` 地标。
- **遗留：** 本次只修前端降级，不排除后端复习接口仍有间歇性 503；需另行结合后端日志排查。生产环境需重新构建并重启前端加载修复。

### 2026-10-11 BFF 资料接口尾斜杠重定向导致保存失败

- **现象：** 真实 Next.js → FastAPI → PostgreSQL 联调中，`PUT /api/proxy/profile/` 返回 307，无法保存画像。
- **排查：** Next.js 将尾斜杠规范化后，代理上游为 `/api/profile`；FastAPI 要求 `/api/profile/`，返回 307。代理使用 `redirect: manual` 且不透传 Location。首次修复使用响应体 cancel，在 GET 的空重定向响应处稳定超时，后端日志只有 307、没有后续 GET。
- **根因：** 两层路由的尾斜杠规范化不同，代理未处理该规范跳转；本机 Node 对空响应体的取消等待又阻止后续转发。
- **修复：** 代理消费重定向响应后，仅对 307/308 的同源、同查询、仅末尾斜杠变化重发一次，保留方法、请求体与超时。拒绝换路径、跨源、凭据和片段跳转；其他重定向保持原处理。
- **验证：** `frontend` 执行直接 Node `scripts/test-bff-redirects.mjs`（`--experimental-strip-types`），exit 0，安全边界通过；`backend` 执行 `../.venv/Scripts/python.exe tests/test_postgresql_bff.py`，exit 0，隔离真实服务下 PUT/GET、属主隔离、登录 Cookie 与 SSE 通过。
- **遗留：** 无接口或鉴权契约变更；需要重新构建并重启生产前端加载修复。

### 2026-10-10 一键启动脚本被误转码，中文显示为“锟斤拷”

- **现象：** 双击 `start.bat`，标题、自检与端口提示出现大量“锟斤拷”；用户同时报告一条未知命令错误，以及 3000 端口被 PID 35344 占用。
- **排查：** 工作区为 255 行 CRLF、无 BOM，排除本次换行损坏。文件可按 UTF-8 解码，却含 1045 个 U+FFFD 替换字符，不能按 GBK 严格解码；`HEAD:start.bat` 同样损坏。历史提交 `77c4328` 的版本能按 GBK 严格解码且没有替换字符。本机 cmd 默认代码页为 936。
- **根因：** GBK 中文曾被按 UTF-8 错误解码并以替换字符保存，随后又被 GBK 控制台读取，形成二次乱码；仅切换代码页无法恢复已丢失的字符。3000 端口占用是独立的启动阻断原因。
- **修复：** 从历史版本逐行恢复 `start.bat` 的原始中文，补回后加的 schema 自检提示，以 GBK、无 BOM、CRLF 保存。全部 ASCII 命令保持一致，保留启动前 `sync_schema` 及失败中止逻辑。
- **验证：** 根目录执行 `python -c "from pathlib import Path; b=Path('start.bat').read_bytes(); s=b.decode('gbk'); assert chr(0xfffd) not in s; assert b.count(b'\r\n') == b.count(b'\n') == 255; assert not b.startswith(bytes.fromhex('efbbbf')); print('start.bat encoding OK')"`，exit 0；编码、换行与无替换字符检查通过。临时目录 cmd 演练（Python、端口、服务启动和 HTTP 等待均用替身）：端口空闲 exit 0，3000 占用 / 补列失败各 exit 1；中文可读，失败分支不启动服务。
- **遗留：** 未启动真实服务或操作真实数据库，未终止用户进程。临时演练复现了乱码，未复现用户报告的首条未知命令错误；修复后各分支无 cmd 错误。重新启动前仍需确认并释放占用的 3000 端口。编辑本脚本须显式使用 GBK，不能按 UTF-8 解码后覆盖保存。

### 2026-10-10 局域网 HTTP 下考公短诊断报 UUID 错误，确认计划发送空幂等键

- **现象：** `http://192.168.1.19:3000` 点击开始短诊断报 `crypto.randomUUID is not a function`；确认计划返回 422，`idempotency_key` 为 `""`、未满足至少8字符。
- **排查：** `examService.examKey` 直接调用仅安全上下文提供的 `randomUUID`；`ExamEnrollment` 先 `setPreview` 再生成确认键，异常留下可点击的预览和初始空键。`ExamWeekPanel` 的调整预览存在相同顺序。
- **根因：** 内网 HTTP 不提供 `randomUUID`；预览发布与幂等键初始化顺序使同一异常进一步变成非法确认请求。
- **修复：** `frontend/lib/examKey.ts` 优先原生UUID，否则用HTTP可用的 `getRandomValues` 生成36字符UUID v4，经 `examService` 统一供诊断、调整和逐题提交使用。两处组件先设置键再显示预览，确认时补齐空键；失败重试复用原键，新预览使用新键。后端校验与幂等契约不变。
- **验证：** 在 `frontend` 执行 `node scripts/test-exam-drafts.mjs`，exit 0；覆盖原生/HTTP键、1000键格式与唯一性、真实组件诊断/确认/调整点击、失败重试和键失败时不发布预览。`node ./node_modules/typescript/bin/tsc --noEmit`，exit 0；类型通过。`node ./node_modules/eslint/bin/eslint.js lib/examKey.ts services/examService.ts components/exam/ExamEnrollment.tsx components/exam/ExamWeekPanel.tsx scripts/test-exam-drafts.mjs scripts/test-exam-interactions.mjs`，exit 0；变更Lint通过。`node ./node_modules/next/dist/bin/next build`，exit 0；生产构建通过。在 `backend` 执行 `python -B tests/test_exam_learning.py`，exit 0；21项临时数据库专项回归通过。
- **遗留：** 未在用户浏览器真实点击；HTTP能力通过测试替身模拟。构建首次在沙箱中遇到路径访问拒绝，后端TestClient首次在沙箱中卡住；相同命令在沙箱外均通过。开发模式刷新页面加载修复；生产模式需重启前端以加载新构建。无需schema同步。

### 2026-10-09 课程答案字母调整后，预生成调度测试误判未通过

- **现象：** 质量门在 `test_pregen_on_pass.py` 失败；预期满分3，实际1，未调度下一课。
- **排查：** API走确定性判分，而测试仍给三题统一填B；当前课程答案已经重排。专项未改公开课判分逻辑。
- **根因：** 测试把会维护的答案字母当固定夹具，LLM全对桩不能覆盖确定性评分。
- **修复：** `test_pregen_on_pass.main` 从数据库副本的实际判分规则构建全对答案，再仅把第二题换为错误字母。
- **验证：** `powershell -ExecutionPolicy Bypass -File scripts/verify.ps1`，exit 0；预生成调度断言及全仓库质量门通过。
- **遗留：** 无；未改业务评分或真实数据库。

### 2026-10-05 本地开发服务遗漏 BFF 代理路由，首页与课程列表整批 404

- **现象：** `admin` 登录成功，`/api/auth/me` 返回 200，但今日待办、错题列表及自建课列表的 `/api/proxy/*` 请求均返回 404。
- **排查：** 未登录请求 `http://localhost:3000/api/proxy/today` 返回 Next.js 的 HTML 404；直接请求后端 `/api/today` 返回 JSON 401。前端 `.next/dev/types/routes.d.ts` 缺少 `/api/proxy/[...path]`，但代理源文件存在、白名单正确；`next typegen` 能发现该路由。
- **根因：** 运行中的 Next.js 开发服务遗漏了 catch-all 代理路由的发现，请求未进入 BFF。已定位故障层；首次扫描为何遗漏尚未确定，不能据此归因于 admin 权限、数据库或上游路径。
- **修复：** 更新 `frontend/app/api/proxy/[...path]/route.ts` 的修改时间，触发开发服务重新扫描；路由表恢复且匿名请求变为 JSON 401。未修改文件内容、业务契约或用户角色。再次遇到时先重启前端开发服务，并按下述命令确认代理恢复。
- **验证：** 根目录执行 `curl.exe --noproxy "*" -s -w " HTTP %{http_code}" http://localhost:3000/api/proxy/today` → 退出码 0，返回 `{"detail":"未登录"}` / HTTP 401，证明请求已进入代理。另以 Python 标准库内存构造本地 admin 的 60 秒验证会话，经 BFF 请求 `/api/auth/me`、`/api/proxy/today`、`/api/proxy/review/questions?page=1&page_size=1` 和 `/api/proxy/custom-courses` → 退出码 0，四项均为 HTTP 200 / JSON；密钥及令牌未打印、未保存。
- **遗留：** 未验证首次扫描遗漏是否可重复；若重启后再次出现，需进一步采集开发服务启动与文件监听日志。账号 `admin` 当前为普通用户角色，与此故障无关。

### 2026-09-20 真实 SQLite 备份曾进入 Git 跟踪树

- **现象：** `backend/exam_agent.db.bak-20260916` 被提交到 `nextjs-auth`（含 `origin/nextjs-auth`），`.gitignore` 的 `*.db.bak` 无法匹配带日期后缀的备份名。
- **排查：** `git ls-files` 命中该文件；`git log --all` 仅 `46717a2`（2026-09-16「自定义课程」）引入。当前运行库 `exam_agent.db` 更新且更大，备份不是唯一数据副本。`.env` 与运行库均未被跟踪。
- **根因：** 备份命名为 `*.db.bak-YYYYMMDD`，既有忽略规则只覆盖恰好以 `.db.bak` 结尾的文件。
- **修复：** `.gitignore` 增加 `*.db.bak-*` / `*.sqlite.bak-*`；从当前跟踪树移除该备份（副本已放到仓库外 `exam-agent-private-backups/`）。未改写 Git 历史、未轮换密码。
- **验证：** `git ls-files` 不再返回数据库或 `.bak`；`git check-ignore -v backend/example.db.bak-20260920` 命中新规则。
- **遗留：** 远端历史仍含该 blob，须由仓库管理员在维护窗口重写历史并强制更新；在此之前不得宣称泄露已消除。若仓库曾对不受信任人员开放，受影响账号需改密。无需轮换未入库的 LLM/API 密钥。


### 2026-09-17 前端启动编译失败：return( 后紧跟 JSX 注释容器
- **现象：** `npm run dev` 启动后访问任意页面 500，编译报
  `./app/login/page.tsx:45:11 Expected ',', got 'ident'` 与
  `./components/layout/AppShell.tsx:54:10` 同款错误，页面无法渲染。
- **排查：** 错误行均为 `return (` 之后、根 JSX 元素之前直接写了 `{/* 注释 */}`。
  `node ./node_modules/typescript/bin/tsc --noEmit` 进一步暴露同款问题共 4 处：
  login/page.tsx、register/page.tsx、AppShell.tsx、TopNav.tsx。
- **根因：** JSX 要求 `return (...)` 括号内是**单个表达式**；`{/* */}` 在该位置被
  解析为一个独立的空表达式容器，其后又跟根元素 `<main>`/`<div>`/`<header>`，
  形成两个相邻表达式，解析器报 `Expected ','`。（同一批改动大概是把 `//` 注释
  机械替换成 `{/* */}` 时放错了位置；JSX 子元素之间的 `{/* */}` 是合法的。）
- **修复：** 4 处均把注释挪到 `return` 上方，改回 JS 注释 `//`，其余代码不动：
  `frontend/app/login/page.tsx`、`frontend/app/register/page.tsx`、
  `frontend/components/layout/AppShell.tsx`、`frontend/components/layout/TopNav.tsx`。
- **验证：** `node ./node_modules/typescript/bin/tsc --noEmit` 无错误；
  `node ./node_modules/next/dist/bin/next build` 构建成功（15/15 页面生成）。
- **遗留：** 无。

### 2026-09-16 自定义课看板 LessonPanel / QuizPanel 兄弟 key 均为 0
- **现象：** 进入自定义课程页，控制台 `Encountered two children with the same key, \`0\``，
  堆栈 `CourseBoard.tsx:364` 的 `QuizPanel`。
- **排查：** `QuizPanel` 题目 key 用的是 `q.index`（1/2/3），选项 key 是 `A/B/C/D`，
  都不是 `0`。同一 fragment 里 `LessonPanel` 与 `QuizPanel` 都写了 `key={contentRev}`，
  `contentRev` 初始为 `0`。
- **根因：** CHG-027 用同一个 `contentRev` 当两个兄弟的 React key，作用域冲突。
  React 报错点落在第二个同 key 节点（QuizPanel）。
- **修复：** key 改为 `lesson-${contentRev}` / `quiz-${contentRev}`，修订后强制重挂保留。
- **验证：** `node ./node_modules/typescript/bin/tsc --noEmit` 无错误。无浏览器自动化，
  未能在页面上确认 Console 已消失。
- **遗留：** 请刷新课程页目视确认控制台警告已消失。

### 2026-09-16 自定义课 GET 新一天讲义并发插入进度撞 UNIQUE 500
- **现象：** `GET /api/custom-courses/1/lessons/2` 返回 500，日志
  `UNIQUE constraint failed: custom_course_progress.user_id, custom_course_progress.course_id, custom_course_progress.day`。
- **排查：** 真实库 `exam_agent.db` 中 course 1 / day 2 讲义已 `ready`，进度行 `id=2` 的
  `studied_at=2026-09-16 06:06:18.886983`（UTC，即本地 14:06:18），与报错时间
  `2026-09-16 14:06:19,044 ROLLBACK` 相差约 1 秒。进度表 `uq_custom_course_progress_day`
  存在且有效，不是缺约束或脏数据。`upsert_progress` 是先 `get_progress_day` 再 INSERT，
  且 `SessionLocal(autoflush=False)`，两个并发 GET 都会判定「无行」再插入。
- **根因：** `GET /lessons/{day}` 生成成功（或已 ready）后 `_ensure_progress_row` 非幂等。
  前端 `LessonPanel` useEffect（开发态 Strict Mode 双挂）+ `getLesson` 对 409
  `generating` 的轮询，会在「讲义已提交 READY、进度行尚未 commit」的窗口再发一次 GET，
  后到的请求 INSERT 撞唯一键，ASGI 未捕获 → 裸 500。胜出的请求其实已经写成功。
- **修复：** `CustomCourseRepository.upsert_progress` 捕获 `IntegrityError`，rollback 后
  按 `(user_id, course_id, day)` 重读，走更新分支（与 `add_lesson` 同构）。
- **验证：** `python tests/test_custom_course_progression.py` 全部通过（含并发 GET Day2
  与「假装看不到已有行」的确定性撞键恢复）；`python tests/test_generation_revision.py`
  16 项通过（更新分支未回归）。
- **遗留：** 自定义课生成接管阈值仍是 120s，超时双开会放大本竞态窗口；本次兜底覆盖该路径，时钟未改。

### 2026-09-16 真实库 ai_learning_chunk 缺失两条部分唯一索引，重复公共卡可被插入
- **现象：** `backend/tests/test_user_isolation.py` L11「重复公共卡被唯一约束拒绝」失败——向
  `ai_learning_chunk` 插入与既有公共卡同 `(day, anchor)` 的重复行，预期抛 `IntegrityError`，实际插入成功。
- **排查：** 只读查询真实库 `exam_agent.db` 的 `sqlite_master`，该表仅有 3 个普通索引
  （`ix_..._owner_user_id` / `ix_..._section_type` / `ix_..._day`），缺失 ORM 定义的两条部分唯一索引
  `uq_chunk_public_day_anchor` / `uq_chunk_owner_day_anchor`。属库与 ORM 漂移（`create_all()` 只补表不补索引）。
  建索引前先查重：公共卡（`owner_user_id='__public__'`）与私有卡按各自唯一键分组均无重复行（共 47 行），可安全补建。
- **根因：** SQLite 库是在两条部分唯一索引进入 ORM 定义之前创建的，此后从未执行过会建索引的路径——
  `python -m scripts.rebuild_chunk_table` 检测到 `owner_user_id` 列已存在时直接跳过（return 0），
  不会走到建索引分支；`sync_schema` 只补列不补索引。
- **修复：** 先备份（`backend/exam_agent.db.bak-20260916`），再对真实库执行两条 DDL：
  ```sql
  CREATE UNIQUE INDEX IF NOT EXISTS uq_chunk_public_day_anchor
      ON ai_learning_chunk (day, anchor) WHERE owner_user_id = '__public__';
  CREATE UNIQUE INDEX IF NOT EXISTS uq_chunk_owner_day_anchor
      ON ai_learning_chunk (owner_user_id, day, anchor) WHERE owner_user_id != '__public__';
  ```
  与 AGENTS.md「数据库注意」中记录的约束定义一致（公共卡哨兵值 `'__public__'`）。
- **验证：** `cd backend && python tests/test_user_isolation.py` → 34 项全部 PASS，L11 由 FAIL 转 PASS。
- **遗留：** 无。注意：今后新建环境仍可能漂移——首次部署后建议跑
  `python tests/test_user_isolation.py` 做环境体检；索引类漂移 `sync_schema` 与 `rebuild_chunk_table` 均覆盖不到，需按本条手工补建。
