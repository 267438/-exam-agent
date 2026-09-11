# 大模型 Agent 学习路线 — 第 3 天

> 日期：2026-08-31 | 面向 Java 工程师 | 每日投入约 60 分钟

---

## 一、学习进度回顾

**Day 2 小测成绩：2.5 / 3**（题1 正确，题2 选 D 应为 A，题3 基本正确但漏了 temperature）

⚠️ **间隔预警**：距上次学习已隔 24 天（8月7日 → 8月31日），遗忘风险高。今天先用 10 分钟复习高遗忘风险知识点，再学新内容。

**已掌握知识点：**
- Day 1: LLM 基础概念 / Agent 核心概念 / Prompt Engineering 基础
- Day 2: Token 与上下文窗口工程含义 / LLM API 调用原理 / 采样参数调优

**今日主题**：间隔复习 + Agent 架构全景（感知→推理→行动→记忆循环）

---

## 二、间隔复习（高遗忘风险知识点）

### 复习 1：Few-shot 示例选择策略（Day 1 内容）

**核心要点回顾**（30 秒自测：能不看笔记说出这几条吗？）：

- **数量**：3-5 个性价比最高，10+ 收益递减
- **顺序**：LLM 有**近因效应**——排在最后的示例影响最大，应打乱顺序或把最相似的放最后
- **选择**：示例要覆盖边界情况，而非只给典型 case
- **工程实践**：用 Embedding 语义检索**动态选择** Few-shot 示例，而非固定示例
- **Prompt 要纳入版本控制**，像管理代码一样管理

### 复习 2：上下文管理三策略（Day 2 内容）

| 策略 | 机制 | Java 类比 | 适用场景 |
|------|------|----------|---------|
| 滑动窗口 | 保留最近 N 轮，丢弃最早 | `LinkedList` 固定容量 | 短对话 |
| 摘要压缩 | 超阈值时 LLM 生成摘要替换历史 | 日志滚动压缩 | 长对话 |
| 检索式记忆 | 全历史入向量库，按需检索 Top-K | `SELECT ... WHERE relevance > 0.7` | 跨会话长期记忆 |

**最佳实践**：三者组合——最近 3 轮保留原文，更早的摘要压缩，跨会话的走检索。

### 复习 3：错误分类与重试策略（Day 2 内容，你上次的薄弱点）

| HTTP 状态码 | 含义 | 是否重试 | 原因 |
|------------|------|---------|------|
| 429 | 限流 | ✅ 重试（退避） | 等一会就好 |
| 500/502/503 | 服务端错误 | ✅ 重试 | 临时故障 |
| 超时 | 网络慢 | ✅ 重试 | 可能成功 |
| **400** | 请求格式错误 | ❌ **不重试** | 重试也没用 |
| **401** | 认证失败 | ❌ **不重试** | 检查 API Key |

**记住**：治本 = 减少请求量（队列限流 / 缓存 / 降级换模型）；治标 = 重试等待（不减少请求量，高峰期照样 429）。

---

## 三、今日 3 个知识点（Day 3）

---

### 知识点 1：Agent 架构全景 — 感知→推理→行动→记忆循环

#### 概念解释

**通俗解释**：前两天你学了 Agent 的各个"零件"（LLM、Prompt、Token、API 调用），今天把它们组装成一台完整的"机器"。Agent 的运行就像人的工作方式：**看任务**（感知）→ **想一想怎么做**（推理）→ **动手做**（行动）→ **记住做了什么**（记忆）→ 再看结果决定下一步……循环往复直到完成。这就是 Agent 区别于普通 LLM 调用的本质——**自主循环**。

**专业定义**：Agent 架构由四个核心模块构成闭环：

```
┌─────────────────────────────────────────────────┐
│                 Agent 执行循环                    │
│                                                  │
│   ┌──────────┐    ┌──────────┐                  │
│   │  感知     │───→│  推理     │                  │
│   │ Perception│    │ Reasoning │                  │
│   └──────────┘    └────┬─────┘                  │
│        ↑               │                        │
│        │          ┌────▼─────┐    ┌──────────┐   │
│   ┌────┴─────┐    │  行动     │───→│  环境     │   │
│   │  记忆     │←───│ Action    │    │ Environment│  │
│   │ Memory    │    └──────────┘    └──────────┘   │
│   └──────────┘         ↑                │         │
│        ↑               └── 观察结果 ─────┘         │
│        │                                         │
│   ┌────┴─────┐                                   │
│   │  终止判断  │  完成？→ 输出结果                  │
│   │  Terminate│  超限？→ 强制停止                  │
│   └──────────┘                                   │
└─────────────────────────────────────────────────┘
```

- **感知（Perception）**：接收任务输入 + 环境反馈（工具返回结果、用户消息）
- **推理（Reasoning）**：LLM 作为"大脑"，基于当前上下文决定下一步（Day 1-2 学的全部内容都在这里）
- **行动（Action）**：执行 LLM 决策——调用工具、生成回复、请求用户澄清
- **记忆（Memory）**：维护执行状态——对话历史（短期）、跨会话知识（长期）
- **终止判断（Termination）**：判断任务完成、达到最大步数、或触发安全熔断

**Java 类比**：这就是一个**事件驱动的状态机**：

```java
// Agent 循环 ≈ 状态机 + 事件循环
while (state != TERMINAL) {
    Event event = perceive();           // 感知
    Action action = reason(event);      // 推理
    Observation obs = execute(action);  // 行动
    memory.update(obs);                 // 记忆
    state = evaluateState();            // 终止判断
}
```

#### Java 工程中的应用场景

1. **智能工单处理系统**：工单进入 → Agent 感知工单内容 → 推理判断需要查哪些数据 → 行动调用业务 API → 记忆已获取的信息 → 判断是否足以解决 → 循环或输出方案。
2. **数据分析助手**：用户提问 → Agent 推理需要什么数据 → 调用 SQL 工具查询 → 观察数据 → 决定是否需要更多维度 → 生成分析报告。

```java
// 完整的 Agent 架构骨架（接口设计）
public interface Agent {
    AgentResult run(TaskInput input);
}

public class LoopAgent implements Agent {
    private final LlmClient llm;                 // 推理引擎
    private final ToolRegistry toolRegistry;     // 行动：工具注册表
    private final AgentMemory memory;            // 记忆
    private final TerminationPolicy termination; // 终止策略
    private final PerceptionLayer perception;    // 感知层

    @Override
    public AgentResult run(TaskInput input) {
        memory.initialize(input);  // 感知：初始化上下文

        while (!termination.shouldStop(memory)) {
            // 1. 感知：组装当前上下文
            LlmRequest request = perception.buildRequest(memory);

            // 2. 推理：LLM 决策下一步
            LlmResponse decision = llm.chat(request);

            // 3. 终止判断：LLM 认为任务完成？
            if (decision.isTaskComplete()) {
                return AgentResult.success(decision.getFinalAnswer());
            }

            // 4. 行动：执行工具调用
            if (decision.hasToolCall()) {
                ToolResult result = executeTool(decision.getToolCall());
                // 5. 记忆：记录观察结果
                memory.addObservation(decision, result);
            }
        }
        // 终止策略触发（最大步数/超时/循环检测）
        return AgentResult.incomplete(termination.getStopReason());
    }

    private ToolResult executeTool(ToolCall call) {
        Tool tool = toolRegistry.get(call.name());
        if (tool == null) {
            return ToolResult.error("工具不存在: " + call.name());
        }
        try {
            return tool.execute(call.arguments());
        } catch (Exception e) {
            return ToolResult.error("工具执行失败: " + e.getMessage());
        }
    }
}
```

#### 常见面试题

> **Q：Agent 架构中，"推理"和"行动"为什么必须分离（而不是让 LLM 直接执行）？这种分离带来了哪些工程价值？**

**参考答案**：

**分离的核心原因：LLM 只能"说"，不能"做"。**

LLM 的输出本质是文本（或结构化的 JSON），它没有能力直接执行数据库查询、调用 API、操作文件系统。必须有一个"执行层"把 LLM 的**意图**转化为**实际操作**。这个分离带来了四个工程价值：

1. **安全性**：LLM 的输出在执行前可以被拦截校验。执行层可以做 Schema 验证、权限检查、危险操作拦截——LLM 说什么是一回事，系统做什么由工程代码决定。这就像 `@PreAuthorize` 注解——权限校验在方法执行前完成，不信任调用方的自觉。

2. **可控性**：工具的执行逻辑、超时、重试、幂等性都在 Java 侧掌控。LLM 决策错误（幻觉工具调用），执行层可以拒绝并反馈"该工具不存在"，Agent 还能继续循环纠正。

3. **可测试性**：推理和行动分离后，可以独立测试——LLM 的决策质量用评估集测试，工具的执行正确性用单元测试。混合在一起就没法测了。

4. **可替换性**：LLM 换模型（GPT-4 → DeepSeek）、工具换实现（MySQL → OceanBase），互不影响。这就是面向接口编程的价值——`LlmClient` 和 `Tool` 都是接口，实现可插拔。

**一句话总结**：推理是"大脑"，行动是"手脚"——大脑会犯错，手脚要有"脊髓反射"级别的保护机制。

---

### 知识点 2：Agent 核心组件的 Java 工程设计

#### 概念解释

**通俗解释**：知道了 Agent 的循环架构，现在要深入每个组件的内部设计。就像你熟悉了 Spring 的 IoC 容器和 Bean 生命周期后，还要知道 `@Autowired`、`BeanPostProcessor`、`@Configuration` 各自怎么用。Agent 的四个组件——**LLM 客户端、工具注册表、记忆存储、终止策略**——每一个都值得用 Java 工程师的视角仔细设计。

**专业定义**：Agent 核心组件的职责边界：

| 组件 | 职责 | 关键设计点 |
|------|------|-----------|
| LlmClient | 封装模型调用 | 重试/超时/流式/参数路由（Day 2 已学） |
| ToolRegistry | 工具注册与发现 | 工具定义（Schema）、动态注册、描述管理 |
| AgentMemory | 状态维护 | 消息历史、Token 管理、压缩策略 |
| TerminationPolicy | 循环控制 | 最大步数、超时、循环检测、完成判断 |

**重点讲 ToolRegistry**——这是 Agent 最有"Java 味"的组件：

工具对 LLM 来说是"一段描述 + 一个可调用的函数"。LLM 只看到描述（JSON Schema），Java 侧负责真正执行。这就像 Swagger/OpenAPI——文档给调用方看，实现由服务端做。

```json
// LLM 看到的工具定义（进入 Prompt 的部分）
{
  "name": "query_enterprise_score",
  "description": "查询指定企业的信用评分。输入统一社会信用代码，返回评分和等级。",
  "parameters": {
    "type": "object",
    "properties": {
      "credit_code": {
        "type": "string",
        "description": "统一社会信用代码，18位"
      }
    },
    "required": ["credit_code"]
  }
}
```

**工具描述的黄金法则**：描述写给 LLM 看，要像写给一个"聪明但完全不了解你系统的新同事"——清晰说明功能、输入输出、边界条件、什么情况该用/不该用。

#### Java 工程中的应用场景

1. **企业数据查询 Agent**：把公司内部 API（企业信用查询、专利检索、工商信息）包装成工具，注册给 Agent。
2. **运维 Agent**：日志查询、服务重启、配置修改等操作各自封装为工具，按风险等级分级（读操作自动执行，写操作需人工审批——这是 Day 19 Human-in-the-Loop 的伏笔）。

```java
// 工具抽象与注册表的 Java 实现
public interface Tool {
    String getName();
    String getDescription();
    Map<String, Object> getParameterSchema();   // JSON Schema
    ToolResult execute(Map<String, Object> arguments);
    ToolRiskLevel getRiskLevel();               // READ / WRITE / DANGEROUS
}

// 用注解 + 反射实现声明式工具定义（模拟 Spring 的思路）
@Retention(RetentionPolicy.RUNTIME)
@Target(ElementType.TYPE)
public @interface AgentTool {
    String name();
    String description();
    ToolRiskLevel riskLevel() default ToolRiskLevel.READ;
}

@AgentTool(
    name = "query_enterprise_score",
    description = "查询指定企业的信用评分。输入统一社会信用代码，返回评分和等级。",
    riskLevel = ToolRiskLevel.READ
)
public class EnterpriseScoreTool implements Tool {

    private final ScoreService scoreService;  // 依赖注入，可 mock 测试

    public EnterpriseScoreTool(ScoreService scoreService) {
        this.scoreService = scoreService;
    }

    @Override
    public ToolResult execute(Map<String, Object> arguments) {
        String creditCode = (String) arguments.get("credit_code");
        // 输入校验——不信任 LLM 给的参数！
        if (creditCode == null || !creditCode.matches("[0-9A-HJ-NPQRTUWXY]{18}")) {
            return ToolResult.error("统一社会信用代码格式不正确，需18位");
        }
        Score score = scoreService.query(creditCode);
        if (score == null) {
            return ToolResult.error("未找到该企业评分记录");
        }
        return ToolResult.success(Map.of(
            "score", score.getValue(),
            "level", score.getLevel()
        ));
    }
}

public class ToolRegistry {
    private final Map<String, Tool> tools = new ConcurrentHashMap<>();

    public void register(Tool tool) {
        tools.put(tool.getName(), tool);
    }

    // 生成给 LLM 看的工具清单（注入 Prompt）
    public String serializeToolsForPrompt() {
        return tools.values().stream()
            .map(tool -> String.format("""
                工具名: %s
                描述: %s
                参数: %s
                风险等级: %s
                """,
                tool.getName(), tool.getDescription(),
                toJson(tool.getParameterSchema()), tool.getRiskLevel()))
            .collect(Collectors.joining("\n"));
    }

    public ToolResult execute(String toolName, Map<String, Object> args) {
        Tool tool = tools.get(toolName);
        if (tool == null) {
            return ToolResult.error("工具不存在: " + toolName + "，可用工具: " + tools.keySet());
        }
        // 风险等级检查（写操作在这里可以插入审批逻辑）
        return tool.execute(args);
    }
}
```

#### 常见面试题

> **Q：Agent 的工具数量是不是越多越好？工具数量增加会带来什么问题？如何优化？**

**参考答案**：

**工具不是越多越好，数量增加会带来三个问题：**

1. **决策准确率下降**：LLM 需要从 N 个工具中选一个，工具越多选择越难。研究表明工具超过 20-30 个后，选错工具的概率显著上升。这就像一个 `Map` 里塞了一百个 key，查询是 O(1) 但"人"找起来是 O(N)——LLM 的注意力同样会分散。

2. **上下文 Token 膨胀**：每个工具的描述都要注入 Prompt。10 个工具约 1000-2000 Token，50 个工具可能 8000+ Token——直接挤占可用上下文，且增加成本。

3. **工具描述冲突**：多个工具功能相近（如 `search_patent` vs `query_patent_info`），LLM 容易混淆或重复调用。

**优化策略：**

- **工具分组 + 动态挂载**：按场景把工具分组（查询组/分析组/操作组），根据任务类型只挂载相关组。类似微服务按域拆分——用户域的服务不需要知道订单域的接口。
- **两级路由**：先用小模型或规则做粗分类，决定启用哪组工具，再用大模型在小组内精细决策。
- **工具描述精写**：宁可花时间打磨描述（明确边界、给出反例），也不要堆数量。
- **废弃工具及时下线**：像清理 dead code 一样清理不再使用的工具定义。

**经验值**：单个 Agent 的活跃工具数控制在 **10-15 个以内**效果最好，超过 20 个就该考虑分组路由或拆分为多个专家 Agent（多 Agent 架构的伏笔，Day 20 见）。

---

### 知识点 3：Agent 状态管理与终止条件设计

#### 概念解释

**通俗解释**：Agent 循环最容易被忽视但最致命的两个问题：**状态怎么管**（Agent 执行到一半挂了怎么办）和**什么时候停**（怎么防止 Agent 陷入死循环烧钱）。前者关系到可靠性，后者关系到成本和安全。你在 Day 1 小测题 3 已经发现了死循环问题——今天系统地解决它。

**专业定义**：

**Agent 状态管理**：
- **无状态 Agent**：每次请求独立，状态由调用方（前端/上游服务）维护并在请求时传入。类似 HTTP 的无状态设计 + JWT。
- **有状态 Agent**：Agent 服务端维护会话状态，支持断点恢复。类似 HttpSession + 服务端 Session。
- **检查点（Checkpoint）**：定期持久化 Agent 状态（对话历史 + 执行进度），崩溃后可从最近检查点恢复。类似数据库 WAL 或游戏存档。

**终止条件（Termination Conditions）**——一个健壮的 Agent 至少要有四道停止保险：

| 终止条件 | 触发时机 | Java 类比 |
|---------|---------|----------|
| 任务完成 | LLM 输出"最终答案"标志 | 正常 return |
| 最大步数 | 迭代超过 N 次（通常 10-20） | `for (i < MAX)` 循环上限 |
| 超时 | 总耗时超过阈值 | `Future.get(timeout)` |
| 循环检测 | 连续 M 次执行相同工具+相同参数 | 死锁检测 / `while(true)` 检测 |

```java
// 终止策略的 Java 实现
public class CompositeTerminationPolicy implements TerminationPolicy {
    private final int maxSteps;
    private final Duration maxDuration;
    private final int maxRepeatedActions;
    private final Map<String, Integer> recentActionCounts = new HashMap<>();
    private Instant startTime;

    @Override
    public boolean shouldStop(AgentMemory memory) {
        // 保险1：最大步数
        if (memory.getStepCount() >= maxSteps) {
            return true;  // stopReason = MAX_STEPS_EXCEEDED
        }
        // 保险2：超时
        if (Duration.between(startTime, Instant.now()).compareTo(maxDuration) > 0) {
            return true;  // stopReason = TIMEOUT
        }
        // 保险3：循环检测（最近3步是否在重复同一动作）
        if (isRepeating(memory.getLastActions(3))) {
            return true;  // stopReason = LOOP_DETECTED
        }
        return false;
    }

    private boolean isRepeating(List<Action> actions) {
        if (actions.size() < 3) return false;
        Action first = actions.get(0);
        return actions.stream().allMatch(a ->
            a.getToolName().equals(first.getToolName()) &&
            a.getArguments().equals(first.getArguments())
        );
    }
}
```

#### Java 工程中的应用场景

1. **长任务 Agent 的断点恢复**：企业尽调 Agent 要跑 30 分钟查几十个数据源，中途服务重启，恢复后从检查点继续而非从头开始。
2. **成本控制**：每个 Agent 任务设 Token 预算上限，超预算强制终止并报告已完成部分。

```java
// 带检查点持久化的 Agent
public class CheckpointableAgent implements Agent {
    private final AgentStateStore stateStore;  // Redis / DB / 文件

    @Override
    public AgentResult run(TaskInput input) {
        String sessionId = input.getSessionId();

        // 尝试从检查点恢复（断点续跑）
        AgentState state = stateStore.load(sessionId);
        if (state == null) {
            state = AgentState.init(input);
        }

        try {
            while (!termination.shouldStop(state)) {
                Action action = reason(state);
                Observation obs = execute(action);
                state.update(action, obs);

                // 每步保存检查点
                stateStore.save(sessionId, state);
            }
            return buildResult(state);
        } catch (Exception e) {
            // 崩溃时状态已在 stateStore，下次可恢复
            throw new AgentCrashedException(sessionId, e);
        }
    }
}
```

#### 常见面试题

> **Q：如何判断 Agent "任务完成"？让 LLM 自己说"我做完了"可靠吗？有哪些增强手段？**

**参考答案**：

**让 LLM 自行声明"完成"是基础方案，但不够可靠**——LLM 可能：
- 过早宣布完成（任务实际没做完，它"以为"做完了）
- 忘了宣布完成（结果已产出但继续空转）
- 在错误的前提上宣布完成（基于幻觉数据得出结论）

**增强手段（按工程成本递增）：**

1. **结构化完成标志**：不靠自由文本判断，要求 LLM 输出固定格式（如 JSON 中的 `"task_complete": true` + `"final_answer": "..."`），工程代码解析判断。把"模糊的自然语言"变成"确定的结构化字段"。

2. **验收条件前置**：任务开始前就让 LLM（或人工）定义"完成的验收标准"（Acceptance Criteria），完成时用第二个 Prompt 让 LLM 对照标准逐条自查。这借鉴了 TDD 思想——先写断言再执行。

3. **确定性校验**：对可验证的结果用代码校验。比如任务是"查询 A、B、C 三家企业的评分"，完成后用代码检查结果里是否包含三家企业——**能用 if 判断的绝不劳烦 LLM**。

4. **独立验证者（Verifier 模式）**：用另一个独立的 LLM 调用来审查结果（新会话、无上下文污染），判断任务是否真正完成。这是多 Agent 架构中"评估器-执行器"分离的雏形。

**工程实践组合**：结构化完成标志（必选）+ 确定性校验（能测则测）+ 验收条件前置（复杂任务）+ 独立验证者（高风险任务）。

---

## 四、动手练习（20-40 分钟）

### 练习目标：实现一个最小可运行的 Agent 骨架

把今天学的架构组装起来，实现一个能跑通完整循环的 Agent。不需要真的调 LLM API——**用 Mock LLM 模拟决策**，聚焦架构本身（就像用 Mockito 测试 Service 层不需要真数据库）。

**任务（30 分钟）：实现 LoopAgent 完整骨架**

```java
// 你需要实现以下组件，让 main 跑通并看到完整循环日志

// 1. MockLlmClient：模拟 LLM 决策（按预设脚本返回）
public class MockLlmClient implements LlmClient {
    private final Queue<LlmResponse> script = new LinkedList<>();

    public MockLlmClient() {
        // 预设决策序列：
        // 第1步：调用工具 query_database({"sql": "SELECT ..."})
        // 第2步：调用工具 query_database({"sql": "SELECT ... WHERE ..."})
        // 第3步：宣布任务完成，输出最终答案
    }

    @Override
    public LlmResponse chat(LlmRequest request) {
        // TODO: 按顺序弹出预设决策
        return null;
    }
}

// 2. 实现 ToolRegistry + 一个模拟工具
public class MockDatabaseTool implements Tool {
    @Override
    public ToolResult execute(Map<String, Object> arguments) {
        // 模拟返回查询结果
        return ToolResult.success(Map.of("rows", 42, "data", "..."));
    }
}

// 3. 实现 CompositeTerminationPolicy（四道保险）
// 4. 实现 LoopAgent 主循环（含每步日志输出）

// 验收 main：
public class Main {
    public static void main(String[] args) {
        var agent = new LoopAgent(mockLlm, toolRegistry, memory, terminationPolicy);
        AgentResult result = agent.run(TaskInput.of("统计本月新增企业数量"));

        // 期望输出：
        // [Step 1] 推理: 需要查询数据库 → 行动: query_database(...)
        // [Step 2] 推理: 需要细化条件 → 行动: query_database(...)
        // [Step 3] 推理: 数据已足够，任务完成
        // [Result] 本月新增企业 42 家
        System.out.println(result);
    }
}
```

**进阶挑战（10 分钟，选做）**：
- 给 MockLlmClient 加一个"死循环脚本"（连续 3 次返回相同工具调用），验证你的循环检测保险能否正确触发终止。

#### 练习验收标准

- [ ] main 方法跑通，能看到 [Step 1/2/3] 的循环日志
- [ ] 四道终止保险中至少实现三道（最大步数/超时/循环检测）
- [ ] 工具执行有 try-catch 保护，工具失败不导致 Agent 崩溃
- [ ] （选做）死循环脚本能被循环检测正确拦截

---

## 五、小测验（3 题）

### 题目 1

你的 Agent 有 40 个工具，发现 LLM 经常选错工具或调用不相关的工具。以下哪个方案**不能**有效改善这个问题？

A. 把工具按业务域分组，根据任务类型只挂载相关组
B. 重新打磨每个工具的 description，明确使用边界和反例
C. 在 Prompt 中增加"请仔细选择工具"的强调指令
D. 用小模型先做任务分类，再决定启用哪组工具

### 题目 2

Agent 执行长任务时服务崩溃。重启后你希望 Agent 能从上次中断的位置继续执行，而不是从头开始。以下哪个设计是正确的？

A. Agent 每步执行后将完整状态（对话历史+执行进度）持久化到检查点存储
B. 把所有状态放在内存里，重启后丢失也没关系，重新执行任务
C. 只持久化最终结果，中间过程不需要保存
D. 让 LLM 自己记住之前的进度（依靠模型的长上下文能力）

### 题目 3

以下是一个 Agent 的终止策略配置。在实际运行中，该 Agent 执行一个复杂任务时经常"没做完就被停"。最可能的原因是什么？

```java
TerminationPolicy policy = CompositeTerminationPolicy.builder()
    .maxSteps(3)                    // ← 注意这里
    .maxDuration(Duration.ofMinutes(10))
    .maxRepeatedActions(2)          // ← 注意这里
    .build();
```

---

## 六、学习策略说明

请回答以上 3 道小测题（可以直接回复选项 + 简要理由）。

根据你的回答，我会按以下策略调整：

- **3 题全对**：Agent 架构已掌握，下次进入 RAG 阶段（Day 4：Embedding 与向量检索基础）
- **答对 2 题**：基本掌握，下次 RAG 内容前先做针对性复习
- **答对 1 题或更少**：下次用另一个实战场景重新讲解 Agent 架构

---

## 七、学习进度记录

```
【学习进度记录】
当前天数：Day 3 / 25
今日日期：2026-08-31
学习主题：间隔复习 + Agent 架构全景（感知→推理→行动→记忆循环）
掌握状态：待评估（取决于小测成绩）
间隔说明：距上次学习隔了24天，已完成 Day1-2 高遗忘知识点复习

已学知识点：
- [x] Day 1: LLM 基础概念（Token / 上下文窗口 / 温度 / 自注意力 / 涌现能力）
- [x] Day 1: Agent 核心概念（感知→推理→行动→记忆循环 / 与工作流引擎对比）
- [x] Day 1: Prompt Engineering（Zero-shot / Few-shot / CoT / 示例选择策略）
- [x] Day 2: Token 工程含义（Token 计费 / 上下文管理三策略）
- [x] Day 2: LLM API 调用原理（流式 / 重试 / 错误分类 / 熔断降级）
- [x] Day 2: 采样参数调优（temperature / top_p / 场景参数路由）
- [x] Day 3: Agent 架构全景（四模块闭环 / 推理与行动分离的工程价值）
- [x] Day 3: 核心组件设计（ToolRegistry / @AgentTool 注解 / 工具描述黄金法则 / 工具数量控制10-15个）
- [x] Day 3: 状态管理与终止条件（检查点恢复 / 四道终止保险 / 任务完成判断增强手段）

薄弱点记录：
- Day 2 题2（错误）：重试是"治标"不是"治本"——重试不减少请求量，队列限流/缓存/降级才治本
- Day 2 题3（遗漏）：Agent 推理场景 temperature 应设 0~0.3；temperature 与 top_p 不能互相矛盾

待学路线：
- [ ] Day 4-7: RAG 检索增强生成（Embedding / 向量检索 / Chunking / Rerank / 混合检索）
- [ ] Day 8-10: 工具调用与 MCP 协议
- [ ] Day 11-13: 记忆系统设计
- [ ] Day 14-16: 规划（ReAct / Plan-and-Execute / Reflexion）
- [ ] Day 17-19: 工作流编排
- [ ] Day 20-22: 多 Agent 协作
- [ ] Day 23-25: 评估与生产部署

间隔复习提醒：
- Day 5 将复习：Agent 终止条件四道保险（今日新学，遗忘风险中）
- Day 6 将复习：上下文管理三策略 + 错误分类重试（Day 2 薄弱点）

下次对话请粘贴以上进度记录，我会据此继续教学。
```

---

> **提示**：请回答 3 道小测题后，将「学习进度记录」内容保存。下次学习时粘贴该记录，我就能从正确位置继续。
