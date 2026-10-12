/**
 * 浏览器布局回归（需已运行的前端、Python 后端依赖和外部 Playwright）。
 * PLAYWRIGHT_MODULE 指向 Playwright 包；LAYOUT_BASE_URL 默认 http://localhost:3000。
 * LAYOUT_SCREENSHOTS 可指定截图目录。所有浏览器 API 请求均被隔离桩拦截；
 * 后端仅在子进程内为不存在的验收用户签发短期令牌，不读写数据库、不调用 LLM。
 */
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";
import fs from "node:fs/promises";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const base = process.env.LAYOUT_BASE_URL || "http://localhost:3000";
assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(new URL(base).hostname), "Layout QA only supports a local frontend");
const screenshots = process.env.LAYOUT_SCREENSHOTS;
const token = execFileSync(process.env.LAYOUT_PYTHON || "python", ["-c", "from app.services.security import issue_token; print(issue_token('layout-preview-only', ttl_hours=1))"], { cwd: path.join(repo, "backend"), encoding: "utf8" }).trim();
const skills = ["时期与单位", "增长量与增长率", "比重与平均数"].map((title, i) => ({ id: `s${i}`, title, outcome: `准确识别${title}，独立完成列式。`, prerequisites: [], available: i < 2, state: i === 0 ? "delayed" : "unmeasured", state_label: i === 0 ? "隔天验证" : "尚未验证", independent_correct: i === 0 ? 3 : 0, independent_total: i === 0 ? 4 : 0, delayed_correct: i === 0 ? 2 : 0, delayed_total: i === 0 ? 3 : 0 }));
const catalog = { title: "资料分析", skills, future_skills: ["综合分析"], content_version: "fixture", available_questions: 20, unpublished_count: 0, notice: "验收数据" };
const tasks = ["起点检查", "时期与单位辨析", "独立练习"].map((title, i) => ({ id: i + 1, plan_id: 1, kind: "practice", title, skill_id: "s0", scheduled_date: "2026-10-10", original_due_date: null, estimated_minutes: [5, 10, 10][i], reason: "先核对资料的时期、单位和所求量。", status: i === 0 ? "completed" : "pending" }));
const plan = { id: 1, revision: 1, status: "active", target_snapshot: { exam: "河南省考", year: null, position: "未知", daily_minutes: 25, experience: "刚开始" }, week_start: "2026-10-05", week_end: "2026-10-11", weekly_minutes: [25, 25, 25, 25, 25, 25, 25], week_snapshot: { focus: skills[0], shortage: false, tasks: [] }, change_history: [] };
const summaries = ["active", "draft", "completed", "failed", "generating"].map((status, i) => ({ id: i + 1, title: ["AI 工作流入门", "Python 数据处理", "公文写作基础", "知识库搭建", "统计学入门"][i], topic: ["AI 工作流", "数据清洗与分析", "公文表达", "检索增强", "概率与统计"][i], status, total_days: 7, passed_days: status === "completed" ? 7 : status === "active" ? 2 : 0, max_unlocked_day: 2, current_day: 3, created_at: "2026-10-01" }));
const titles = ["从任务到工作流", "模型与工具的边界", "搭建第一个可运行的工作流", "检索与上下文", "评估与迭代", "失败恢复", "交付你的成果"];
const days = titles.map((topic, i) => ({ day: i + 1, title: topic, topic, stage: "工作流基础", difficulty: "基础", status: i < 2 ? "done" : i === 2 ? "unlocked" : "locked", study_date: "", quiz_score: i < 2 ? 3 : null, quiz_total: i < 2 ? 3 : null, learned_count: 0, objectives: ["理解任务输入和输出"], estimated_minutes: 25, practice_available: true }));
const questions = [1, 2, 3].map(index => ({ index, chunk_id: index, content: `工作流练习 ${index}：如何界定输入和输出？`, question: `工作流练习 ${index}：如何界定输入和输出？`, options: [{ key: "A", text: "先明确输入和预期结果" }, { key: "B", text: "直接增加步骤" }], has_options: true, knowledge_point: "工作流边界" }));
const markdown = "### 明确输入与输出\n\n一个工作流从可检验的目标开始。先写清输入数据与最终结果，再选择模型或工具。\n\n" + "将复杂任务拆成可以独立验证的步骤。每个步骤保留一个明确的输入与输出，出现错误时能够定位到具体环节。\n\n".repeat(18);
const detail = { ...summaries[0], level: "基础", source_mode: "llm", target_days: 7, daily_minutes: 25, description: "", learner_identity: "", outline: { title: summaries[0].title, total_days: 7, days, assumptions: [], follow_up_question: "" }, assumptions: [], follow_up_question: "", materials_count: 0, confirmed_at: "2026-10-01", outline_ai_review: {}, outline_ai_reviewed_at: "", outline_ai_review_model: "", error_message: "", ai_review_available: false, ai_review_model_name: "", days };
let homeMode = "active";
let shelfMode = "active";
const unexpected = [];
const writes = [];
const errors = [];
const browser = await chromium.launch({ channel: process.env.LAYOUT_BROWSER || "msedge", headless: true });
try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  await context.addCookies([{ name: "session", value: token, url: base, httpOnly: true }]);
  await context.route("**/api/**", async route => {
    const request = route.request();
    const url = new URL(request.url());
    const p = url.pathname.replace("/api/proxy/", "");
    const day = Number(url.searchParams.get("day") || 3);
    if (request.method() !== "GET") writes.push(`${request.method()} ${p}`);
    let data;
    if (url.pathname === "/api/auth/me") data = { id: "layout-preview-only", display_name: "布局验收", is_platform_admin: false, monthly_token_quota: 100000, token_used_month: 10000, token_remaining: 90000, usage_month: "2026-10" };
    else if (p === "today") data = { as_of: "2026-10-10", platform: { current_day: 3, max_unlocked_day: 2, total_days: 7, completed: false, generation_status: "active" }, reviews: { count: 4, max_overdue_days: 2, weak_count: 1 }, courses: homeMode === "empty" ? [] : [{ course_id: 1, ...summaries[0], completed: false, lesson_status: "ready" }], public_courses: homeMode === "empty" ? [] : [{ course_slug: "agent-learning", title: "Agent 工程入门", current_day: 3, total_days: 7, max_unlocked_day: 2, completed: false, status: "active", touched_at: "2026-10-10" }], todos: homeMode === "empty" ? [] : [{ kind: "learn_day", priority: 1, day: 3, total_days: 7, course_slug: "agent-learning", course_title: "Agent 工程入门", status: homeMode === "pending" ? "pending_review" : "active", max_overdue_days: 0, weak_count: 0 }, { kind: "course_lesson", priority: 2, day: 3, total_days: 7, course_id: 1, course_title: summaries[0].title, status: "ready" }, { kind: "review_due", priority: 3, count: 4, course_slug: "agent-learning", course_title: "Agent 工程入门", max_overdue_days: 2, weak_count: 1 }, { kind: "exam_session", estimated_minutes: 25, count: 2, status: "active", course_title: "资料分析专项" }] };
    else if (p === "review/questions") data = { items: [], total: 2 };
    else if (p === "custom-courses") data = { items: shelfMode === "empty" ? [] : summaries, total: shelfMode === "empty" ? 0 : summaries.length };
    else if (p === "custom-courses/1") data = detail;
    else if (p === "custom-courses/1/recalls") data = { items: [], count: 0, total: 0 };
    else if (/custom-courses\/1\/lessons\/\d+\/ai-review$/.test(p)) data = { course_id: 1, day: 3, ai_review: {}, ai_review_available: false, ai_review_model_name: "", ai_reviewed_at: "", ai_review_model: "" };
    else if (/custom-courses\/1\/lessons\/\d+$/.test(p)) data = { course_id: 1, day: Number(p.split("/").at(-1)), day_title: titles[2], status: "ready", lesson_markdown: markdown, knowledge_points: ["工作流边界"], quiz: questions, prior_misses: [], error_message: "", ai_review_available: false, ai_review_model_name: "" };
    else if (/custom-courses\/1\/quiz\/\d+$/.test(p)) data = { course_id: 1, day: Number(p.split("/").at(-1)), total: 3, questions };
    else if (p === "ai-learning/progress") data = { current_day: 3, max_unlocked_day: 2, total_days: 7, course_slug: "agent-learning", course_title: "Agent 工程入门", allow_generated_days: true, last_study_date: "2026-10-09", days_since_last: 1, learned_count: 6, weak_points: [], progress_notes: [], review_due: 0, review_total: 3, days };
    else if (p === "ai-learning/review/due") data = { as_of: "2026-10-10", count: 0, max_overdue_days: 0, items: [] };
    else if (p === "ai-learning/quiz") data = { day, questions, answer_exposed: false, note: "", all_done: false, generation_status: "active" };
    else if (p === "ai-learning/lesson") data = { day, topic: titles[day - 1], stage: "工作流基础", difficulty: "基础", status: "unlocked", prev_day: day > 1 ? day - 1 : null, next_day: day + 1, total_chars: markdown.length, knowledge_count: 1, sections: [{ chunk_id: day, section_type: "knowledge", section_label: "核心知识", sub_types: [], title: "明确输入与输出", content: markdown, char_count: markdown.length }], prior_misses: [], generation_status: "active", project_contract: { version: 1, project: "工作流练习", artifact: "一个可以运行的最小工作流", objectives: ["明确输入和输出"], checks: ["完成一次运行"], sources: [] }, practice_evidence: null };
    else if (p === "exam/catalog") data = catalog;
    else if (p === "exam/today") data = { status: "active", as_of: "2026-10-10", plan, tasks, budget: 25, expired: false, overdue_count: 0 };
    else if (p === "exam/progress") data = { skills, plan, tasks, recent_attempts: [], diagnostic_task: null, notice: "任务完成与能力验证分别记录。" };
    else { unexpected.push(`${request.method()} ${url.pathname}`); return route.fulfill({ status: 500, json: { detail: "Unmocked browser request" } }); }
    return route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.on("pageerror", error => errors.push(error.message));
  const open = async (route, selector) => { await page.goto(`${base}${route}`); await page.locator(selector).first().waitFor(); };
  const fits = async label => {
    const overflow = await page.evaluate(() => [...document.querySelectorAll("main, [role=tabpanel], body")].filter(el => el.getClientRects().length).map(el => ({ tag: el.tagName, overflow: el.scrollWidth - el.clientWidth })).filter(item => item.overflow > 2));
    if (overflow.length) console.log(await page.evaluate(() => [...document.querySelectorAll("body *")].filter(el => el.getClientRects().length && (el.getBoundingClientRect().right > innerWidth + 1 || el.getBoundingClientRect().left < -1)).slice(0, 10).map(el => ({ tag: el.tagName, text: el.textContent.slice(0, 70), className: el.className, right: el.getBoundingClientRect().right }))));
    assert.deepEqual(overflow, [], `${label}: horizontal overflow ${JSON.stringify(overflow)}`);
  };
  if (screenshots) await fs.mkdir(screenshots, { recursive: true });
  await open("/", "article[aria-label='今天这一讲']");
  assert.equal(await page.locator("html").getAttribute("data-bg"), "mist", "Fresh browser uses mist theme");
  await page.getByRole("button", { name: "背景", exact: true }).click();
  await page.getByRole("button", { name: "水墨山水", exact: true }).click();
  await page.reload();
  await page.locator("article[aria-label='今天这一讲']").waitFor();
  assert.equal(await page.locator("html").getAttribute("data-bg"), "ink", "Existing background choice survives reload");
  await page.getByRole("button", { name: "背景", exact: true }).click();
  await page.getByRole("button", { name: "纯纸面", exact: true }).click();
  assert.equal(await page.locator("html").getAttribute("data-bg"), "plain");
  await page.getByRole("button", { name: "雾青山水", exact: true }).click();
  await page.reload();
  await page.locator("article[aria-label='今天这一讲']").waitFor();
  assert.equal(await page.locator("html").getAttribute("data-bg"), "mist", "New background choice survives reload");
  for (const width of [1440, 1024, 736, 390, 320]) {
    await page.setViewportSize({ width, height: width >= 1024 ? 1000 : 844 });
    for (const [route, selector, name] of [["/", "article[aria-label='今天这一讲']", "home"], ["/courses", ".course-menu", "courses"], ["/public-courses/agent-learning", "#public-lesson .reader-section", "public-reader"], ["/courses/1", ".reader-panel [title='剩余阅读时长']", "custom-reader"], ["/exam", ".study-tabs", "exam"]]) {
      await open(route, selector);
      await fits(`${name} ${width}`);
      if (screenshots && [1440, 390].includes(width)) {
        await page.locator("img:visible").evaluateAll(images => Promise.all(images.map(image => {
          if (image.complete) {
            if (!image.naturalWidth) throw new Error(`Image failed: ${image.currentSrc}`);
            return;
          }
          return new Promise((resolve, reject) => {
            image.addEventListener("load", resolve, { once: true });
            image.addEventListener("error", () => reject(new Error(`Image failed: ${image.currentSrc}`)), { once: true });
          });
        })));
        await page.screenshot({ path: path.join(screenshots, `${name}-${width}.png`), fullPage: true });
      }
    }
  }
  await page.setViewportSize({ width: 1440, height: 1000 });
  const dragGrip = async (grip, dx, dy) => {
    const box = await grip.boundingBox();
    assert.ok(box, "Resize grip is visible");
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + dx, box.y + box.height / 2 + dy, { steps: 10 });
    await page.mouse.up();
  };
  for (const [route, name] of [["/public-courses/agent-learning", "public"], ["/courses/1", "custom"]]) {
    await open(route, ".reader-panel:visible");
    const widthGrip = page.getByRole("separator", { name: "调整教练区域宽度" });
    const heightGrip = page.getByRole("separator", { name: "调整教练区域高度" });
    const coach = page.locator(`[id='${await heightGrip.getAttribute("aria-controls")}']`);
    const question = page.locator("aside input").first();
    await question.fill("拖动时保留我的问题");
    const originalWidth = (await page.locator("aside").boundingBox()).width;
    await dragGrip(widthGrip, 180, 0);
    assert.ok((await page.locator("aside").boundingBox()).width >= originalWidth + 170, "Drag right expands coach width");
    const originalHeight = (await coach.boundingBox()).height;
    await dragGrip(heightGrip, 0, -100);
    assert.ok((await coach.boundingBox()).height >= originalHeight + 85, "Drag up expands coach height");
    assert.equal(await question.inputValue(), "拖动时保留我的问题", "Resizing keeps coach mounted");
    const saved = await page.evaluate(() => localStorage.getItem("exam-agent:learning-sidebar:v1"));
    const savedWidth = (await page.locator("aside").boundingBox()).width;
    const savedHeight = (await coach.boundingBox()).height;
    if (screenshots) await page.screenshot({ path: path.join(screenshots, `${name}-coach-expanded.png`) });
    await page.reload();
    await widthGrip.waitFor();
    await page.waitForFunction(expected => Math.abs(document.querySelector("aside").clientWidth - expected) < 2, savedWidth);
    assert.equal(await page.evaluate(() => localStorage.getItem("exam-agent:learning-sidebar:v1")), saved);
    assert.ok(Math.abs((await coach.boundingBox()).height - savedHeight) < 3, "Reload restores height");
    await dragGrip(widthGrip, 2000, 0);
    assert.ok((await page.locator("aside").boundingBox()).width <= 640, "Sidebar width is bounded");
    await page.setViewportSize({ width: 1024, height: 768 });
    await page.waitForFunction(() => document.querySelector("aside").clientWidth <= 504);
    assert.ok((await page.locator("main").last().boundingBox()).width >= 520, "Viewport shrink protects reading width");
    await fits(`${name} sidebar expanded at 1024`);
    await page.setViewportSize({ width: 1440, height: 1000 });
    await widthGrip.press("Home");
    assert.equal(Math.round((await page.locator("aside").boundingBox()).width), 260);
    await widthGrip.press("ArrowRight");
    assert.equal(Math.round((await page.locator("aside").boundingBox()).width), 280);
    const keyboardHeight = (await coach.boundingBox()).height;
    await heightGrip.press("ArrowUp");
    assert.ok((await coach.boundingBox()).height > keyboardHeight + 15);
    await heightGrip.dblclick();
    await widthGrip.dblclick();
    assert.equal(Math.round((await page.locator("aside").boundingBox()).width), 280);
  }
  await open("/courses", ".course-menu");
  await page.getByRole("button", { name: /^待确认/ }).click();
  assert.equal(await page.locator("article").count(), 1);
  await page.getByRole("button", { name: /^全部/ }).click();
  await page.locator(".course-menu summary").first().click();
  await page.getByRole("button", { name: "删除课程", exact: true }).first().click();
  assert.equal(await page.getByRole("dialog").count(), 1);
  await page.getByRole("button", { name: "保留课程", exact: true }).click();
  assert.equal(await page.getByRole("dialog").count(), 0);
  for (const route of ["/public-courses/agent-learning", "/courses/1"]) {
    await open(route, ".reader-panel [title='剩余阅读时长']");
    await page.waitForTimeout(2200);
    await page.getByRole("tab", { name: "小测", exact: true }).click();
    const gate = page.getByText(/当前进度：阅读/);
    await gate.waitFor();
    const paused = await gate.innerText();
    await page.waitForTimeout(2200);
    assert.equal(await gate.innerText(), paused, `${route}: hidden lecture must pause`);
    if (route.startsWith("/public-courses")) {
      await page.getByRole("tab", { name: "实战自评", exact: true }).click();
      await page.waitForTimeout(2200);
      await page.getByRole("tab", { name: "小测", exact: true }).click();
      assert.equal(await gate.innerText(), paused, "Practice must not count as lecture reading");
    }
    await page.getByRole("button", { name: "我已读完，直接开始" }).click();
    const answer = page.locator("input[type=radio]").first();
    await answer.check();
    await page.getByRole("tab", { name: "讲义", exact: true }).click();
    await page.getByRole("tab", { name: "小测", exact: true }).click();
    assert.equal(await answer.isChecked(), true, `${route}: answer retained`);
    await page.getByRole("tab", { name: "小测", exact: true }).press("ArrowRight");
    assert.match(await page.locator("[role=tab][aria-selected=true]").innerText(), /到期/);
    const panel = await page.locator("[role=tab][aria-selected=true]").getAttribute("aria-controls");
    assert.equal(await page.locator(`[id='${panel}']`).isVisible(), true, "Selected tab controls a visible panel");
  }
  await open("/public-courses/agent-learning", "#public-lesson");
  const main = page.locator("main").last();
  const asideTop = await page.locator("aside").evaluate(el => el.getBoundingClientRect().top);
  await main.evaluate(el => { el.scrollTop = 600; });
  assert.equal(await page.locator("aside").evaluate(el => el.getBoundingClientRect().top), asideTop);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "大纲", exact: true }).click();
  await page.getByRole("dialog").waitFor();
  await page.keyboard.press("Escape");
  assert.equal(await page.getByRole("dialog").count(), 0);
  await page.getByRole("button", { name: "教练", exact: true }).click();
  await page.getByRole("dialog").waitFor();
  await page.keyboard.press("Escape");
  for (const state of ["empty", "pending"]) {
    homeMode = state;
    await open("/", state === "empty" ? "a[href='/courses/new']" : "article[aria-label='今天这一讲']");
    if (state === "pending") assert.match(await page.locator("article[aria-label='今天这一讲']").innerText(), /去确认 Day 3/);
    await fits(`home ${state}`);
  }
  shelfMode = "empty";
  await open("/courses", "a[href='/courses/new']");
  await page.getByText("创建第一门课程").waitFor();
  await fits("empty shelf");
  await open("/exam", ".study-tabs");
  for (const tab of ["本周安排", "能力地图", "学习记录", "今日训练"]) {
    await page.getByRole("tab", { name: tab, exact: true }).click();
    const panel = await page.locator("[role=tab][aria-selected=true]").getAttribute("aria-controls");
    assert.equal(await page.locator(`[id='${panel}']`).isVisible(), true);
    await fits(`exam ${tab}`);
  }
  assert.deepEqual(writes, [], "Browsing and cancelling must not write or generate");
  assert.deepEqual(unexpected, [], "All API calls must stay inside fixtures");
  assert.deepEqual(errors, [], "No client runtime errors");
  console.log("PASS: mist default, legacy/new background persistence and loaded artwork; 5 pages × 5 widths; sidebar resizing, keyboard/reset and input retention; filters, reading pause, answer retention, tabs/drawers and empty states; no API writes or client errors.");
} finally { await browser.close(); }
