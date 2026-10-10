# Java 基础学习

面向已会写一点 Java、准备把「能跑」升级成「说得清」的工程师。每天约 60 分钟，共 12 天。过关规则与平台课一致：**小测满分**才进入下一天。

## 怎么维护

1. 改对应 `day-NN.md`，保持标题 `# Java 基础学习 — 第 N 天`。
2. 每个知识点保留四级标题：`概念解释` / `Java 工程中的应用场景` / `常见面试题`。
3. 小测**答案不写进讲义**：选择题的正确字母与解释维护在同目录 quiz-rules.json（判分与讲义选项必须一致，改选项后同步改该文件）；文字题判分对照知识点原文。
4. 不要加「学习进度记录」代码块（那是作者私人日志，公开课 ingest 不会、也不该写入学员进度）。
5. 引擎带 `course_slug` 之后：`python -m scripts.ingest_ai_learning --slug java-basics --check`。

## 来源与许可

教学改写基于 [Snailclimb/JavaGuide](https://github.com/Snailclimb/JavaGuide)（Apache-2.0），原文见《Java 面试指北》2.1 节。本课不是百科转载：删了配图与超长 FAQ，补了 Java SE 21 仍成立的约束（值传递、包装缓存范围、`BigDecimal.equals` 看 scale、`String` 在 Java 9+ 用 `byte[]` 存储等）。

集合、并发、JVM、IO、语言新特性不在本课范围。
