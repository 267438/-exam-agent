# 大模型 Agent 学习契约（exam-agent-repair track）

> 本文件是本学习路线的**唯一规则来源**。凡与本文件冲突的旧约定（尤其是 Day 1–4 课文文末那句
> 「下次对话请粘贴进度记录」），一律**作废**，以本文件为准。
>
> 建立日期：2026-09-10　|　主战场：本仓库 `backend/`（Python 3.11）　|　权威进度源：`docs/ai-learning/progress.json`

---

## 一、为什么要有这份契约

修复前的三个事实（对应修复计划的「现象与根因」）：

1. **进度不是状态机，是「下次对话请粘贴」协议**。每天课文末尾都是同一句「下次学习时粘贴该记录」，
   完成练习**不会触发任何写文件动作**，所以「学完当天不会进入下一天」。
2. **掌握状态永远停在「待评估」**。Day 1–4 的进度块都写着 `掌握状态：待评估（取决于小测成绩）`，
   聊天里判过分，课文文件也不会改写；Day 3 小测未作答仍然进入了 Day 4，说明翻页没有门槛。
3. **答案只活在聊天里**。课文是静态教材，第二次点进来看到的还是当天的题目和旧 Q&A。

结论：修复的抓手不是再写一篇更长的课文，而是**把「达标」定义成可机读的门槛，并在同一轮操作里翻页**。

---

## 二、交付语言与产出物

| 项 | 约定 |
|---|---|
| 交付语言 | **Python 3.11**，代码只写在本仓库 `backend/` 下 |
| 练习形态 | 练习**必须能在本仓库运行**（命令 + 期望输出） |
| Day 1–4 旧课 | 其 Java 示例只作**类比材料**，不作为作业提交物 |
| 每天产出 | **1 个可运行改动 + 1 条验证命令**，而不是一篇概念长文 |

**没有验证命令的章节不算完成。**

---

## 三、掌握门槛（两关都过才允许翻页）

| 关卡 | 内容 | 判定方式 |
|---|---|---|
| 概念速查 | 当天 3 题 | 全部作答并落盘到 `docs/ai-learning/logs/dayNN-attempt.md` → `quiz_submitted=true` |
| 仓库验收 | 当天验收命令 | 在本仓库跑通、退出码 0 → `repo_check_passed=true` |

- **小测未作答 = 当天未完成，禁止开启下一天。**
- 两关都真 → 当场运行 `python scripts/advance_learning_day.py` 翻页。
- **过渡豁免（仅针对旧 Day 4）**：旧课件的小测没有标准答案、题面是模板，
  允许 `python scripts/advance_learning_day.py --allow-quiz-only` 只要求小测一关，避免卡死。

---

## 四、进度只认 `progress.json`

| 角色 | 文件 | 规则 |
|---|---|---|
| 权威进度源 | `docs/ai-learning/progress.json` | 续课/翻页只看它 |
| 唯一入口 | `docs/ai-learning/README.md` | **由脚本生成**，第二次点进来只看这一页 |
| 教材（只读） | `docs/ai-learning/*.md`、`dayNN-*.md` | 程序**不得回写**；作答**不得**改题目区 |
| 作答留痕 | `docs/ai-learning/logs/dayNN-attempt.md` | 小测/练习的实际作答与判定 |

- **废除**「下次对话请粘贴学习进度记录」协议。旧 Day 1–4 文末那句话不再有效。
- 第二次进入学习，**打开 README**，不要去翻上一篇已答完的课文。

---

## 五、每天的标准动作（4 步）

1. 打开 `docs/ai-learning/README.md`，点「当前课」链接，读当天课文。
2. 按课文改本仓库代码，跑验收命令，直到退出码 0。
3. 作答 3 题，把作答写到任意一个文件（如 `docs/ai-learning/logs/dayNN-attempt.md`）。
4. 翻页：

```bash
python scripts/advance_learning_day.py --record-quiz docs/ai-learning/logs/dayNN-attempt.md --repo-check-passed
```

脚本会：校验门槛 → 未达标则**退出码 1 且不改 `current_day`**；达标则把当天记入 `completed_days`、
`current_day += 1`、**确保下一天课文文件存在**（缺失则生成骨架）、重写 `README.md`。

只想重写 README、不翻页时用：`python scripts/advance_learning_day.py --sync`

---

## 六、`progress.json` 字段

| 字段 | 含义 |
|---|---|
| `track` | 学习路线标识，固定 `exam-agent-repair` |
| `current_day` | **要学的那一天**（不是已完成的那一天） |
| `status` | `in_progress`（当天未达标）/ `ready_for_next`（上一课已过门槛、下一天文件应存在）/ `completed` |
| `completed_days` | 已通过门槛的天数列表（只记编号） |
| `quiz_submitted` | 当天小测是否已作答落盘 |
| `repo_check_passed` | 当天仓库验收命令是否跑通 |
| `next_artifact` | 下一天应产出的课文路径（相对仓库根） |
| `updated_at` | 最近一次由脚本写入的日期 |

**禁止**用课文里的「学习进度记录」代码块当权威状态。

---

## 七、遗留豁免（一次性，写清不留暗账）

- Day 3 小测**从未作答**，当时按学习者意愿推进到 Day 4（`2026-08-31.md` 有记录）。
  故初始 `completed_days = [1, 2, 3]`，但 `quiz_submitted = false` —— Day 4 的作业**还没交**，
  **不允许**把 Day 4 标成已完成。
- 「学完 Day 3 和 Day 4 之后再开启 Day 5」是**旧节奏约定**，已被本契约的
  「门槛通过即翻页」替代：门控由 `progress.json` 决定，不再靠人工喊停。

---

> 产品侧的「自定义学习计划」（任意科目、数据在 SQLite `custom_curricula`）见
> `docs/plans/2026-09-11-custom-learning-plan.md`，与本 track 的进度文件无关。
