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
