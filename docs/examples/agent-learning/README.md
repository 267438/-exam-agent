# Agent 课练习包与 Day 5–25 实战入口

使用 JDK 17，无第三方依赖。`LearningWorkbench` 提供消息配对、受限循环、错误分类、预算和向量边界；`PracticeLab` 按讲输出固定输入/结果及失败案例。二者都是本地 Mock，不证明真实模型的质量或语义检索效果。25 天是25个学习单元的建议节奏，不是生产能力保证。

在本目录执行：

```powershell
javac -encoding UTF-8 --release 17 -d "$env:TEMP/agent-learning-classes" LearningWorkbench.java HttpLlmDemo.java PracticeLab.java
java "-Dstdout.encoding=UTF-8" -cp "$env:TEMP/agent-learning-classes" LearningWorkbench
java "-Dstdout.encoding=UTF-8" -cp "$env:TEMP/agent-learning-classes" PracticeLab day1
```

先确认 `JAVA_HOME` 指向 JDK 17，并用该目录下的 `java -version` 核对。若系统默认仍是 Java 8，把命令中的 `javac`/`java` 换成 JDK 17 的绝对路径。类文件放临时目录，不写入课程资料。

其他讲次把 `day1` 替换为 `day2`、`day3`、`day4`，或用 `all` 跑全套。在仓库根目录可执行 `powershell -ExecutionPolicy Bypass -File scripts/verify-agent-learning.ps1`（其他机器用 `-JdkHome <JDK17目录>`）。

Day 1–4 先运行基线，再按 [固定数据与迁移练习](practice-data.md) 修改一个函数或用例，观察失败并修复，保存 `EVIDENCE mock` 输出。Day 1 五例抽取记录；Day 2 区分限流/额度及计入所有预算项；Day 3 步数与模型/工具截止时间；Day 4 五条关键词/人工向量对照。Day 5–25 的公共讲义已齐全，沿用这些接口逐讲编码，固定资料、十条查询、编译骨架与失败案例见 [后续实战指南](advanced-practice.md)。后续片段是需自己完成的接口草图；PracticeLab 的可运行参考实现仍覆盖 Day 1–4。真实 API 与真实 Embedding 是独立扩展，另记结果。

时间预算使用单调时钟，等待中的模型和工具共享任务截止时间。取消请求中断，不能撤销副作用或强制终止不响应中断的工具。练习只使用可中断 Mock 和只读工具；生产实现仍须客户端超时、最小权限、审批及幂等。

`HttpLlmDemo` 只演示一次非流式 HTTP 请求。它不解析 JSON、执行工具或自动重试；真实 SDK 消息格式和校验需要在后续课程补齐。仅在需要实际调用且已配置环境变量时运行：

```powershell
# LEARNING_LLM_BASE_URL 指向厂商 OpenAI 兼容的 /v1 基础地址。
# LEARNING_LLM_MODEL 和 LEARNING_LLM_API_KEY 使用你已有的模型和密钥；不写入源码/Git。
java -cp "$env:TEMP/agent-learning-classes" HttpLlmDemo "用三句话解释 Agent"
```

记录测试命令、退出码、实际结果与失败边界，在看板提交实战自评。服务器不执行这些代码；小测满分、实战自评、到期回忆是不同证据。

参考：[工具调用消息](https://developers.openai.com/api/docs/guides/function-calling)、[Schema 约束与 JSON mode](https://developers.openai.com/api/docs/guides/structured-outputs)。
