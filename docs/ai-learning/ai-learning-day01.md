# 大模型 Agent 学习路线 — 第 1 天

> 日期：2026-08-07 | 面向 Java 工程师 | 每日投入约 60 分钟

---

## 一、学习进度回顾

**当前状态：首次学习，建立完整路线。**

### 完整学习路线（25 天）

| 阶段          | 天数     | 主题                                       | 难度   |
| ----------- | ------ | ---------------------------------------- | ---- |
| **基础概念**    | Day 1  | LLM 基础 + Agent 核心概念 + Prompt Engineering | ★☆☆  |
|             | Day 2  | Token / 上下文窗口 / 温度参数 + API 调用原理          | ★☆☆  |
|             | Day 3  | Agent 架构全景：感知→推理→行动→记忆循环                 | ★★☆  |
| **RAG**     | Day 4  | Embedding 与向量检索基础                        | ★★☆  |
|             | Day 5  | Chunking 策略与 Rerank 重排序                  | ★★☆  |
|             | Day 6  | 混合检索 + RAG 完整管道 Java 实现                  | ★★★  |
|             | Day 7  | RAG 进阶：Lost in the Middle / 自查询 / 纠错     | ★★★  |
| **工具调用**    | Day 8  | Function Calling 原理与 Java 实现             | ★★☆  |
|             | Day 9  | MCP 协议：从 Function Calling 到标准化           | ★★★  |
|             | Day 10 | 工具调用安全：Schema 验证 / 权限分级 / 失败处理           | ★★★  |
| **记忆系统**    | Day 11 | 短期记忆：对话窗口管理与上下文压缩                        | ★★☆  |
|             | Day 12 | 长期记忆：向量存储 / 摘要记忆 / 实体记忆                  | ★★★  |
|             | Day 13 | 记忆架构设计：分层记忆与 Java 工程实现                   | ★★★  |
| **规划**      | Day 14 | ReAct 范式：推理与行动交替循环                       | ★★☆  |
|             | Day 15 | Plan-and-Execute：先规划后执行                  | ★★★  |
|             | Day 16 | Reflexion 反思与自纠错机制                       | ★★★  |
| **工作流编排**   | Day 17 | Agent 工作流模式：DAG / 状态机 / 事件驱动             | ★★★  |
|             | Day 18 | LangGraph 状态机编排与 Java 对照实现               | ★★★  |
|             | Day 19 | Human-in-the-Loop：人机协同审批设计               | ★★★  |
| **多 Agent** | Day 20 | 多 Agent 协作架构：分层 / 辩论 / 流水线               | ★★★  |
|             | Day 21 | A2A 协议与 Agent 间通信                        | ★★★★ |
|             | Day 22 | 多 Agent 失败模式与工程防御                        | ★★★★ |
| **评估与部署**   | Day 23 | Agent 评估方法：轨迹评估 / 端到端评估                  | ★★★  |
|             | Day 24 | 生产部署：监控 / 漂移检测 / 成本控制                    | ★★★★ |
|             | Day 25 | 综合实战：构建一个完整的 Java Agent 项目               | ★★★★ |

---

## 二、今日 3 个知识点（Day 1）

---

### 知识点 1：大语言模型（LLM）基础概念

#### 概念解释

**通俗解释**：大语言模型就像一个"读完了互联网所有文字的超级实习生"。你给它一段话，它根据读过的内容预测"接下来最可能说什么"。它不是在"搜索"答案，而是在"生成"最合理的续写。

**专业定义**：大语言模型（LLM, Large Language Model）是基于 Transformer 架构的神经网络，通过在海量文本上做"下一个 Token 预测"训练，获得了语言理解、推理和生成能力。核心机制是**自注意力（Self-Attention）**——模型在生成每个词时，能同时"看到"输入中的所有词并计算它们的相关性权重。

**关键术语**：

- **Token**：模型处理文本的最小单位。不等于"词"也不等于"字"——英文中 1 Token ≈ 0.75 个单词，中文中 1 个汉字 ≈ 1-2 个 Token。Java 工程师可以类比为"字符串编码后的基本单元"，类似 `String.charAt()` 但粒度不同。
- **上下文窗口（Context Window）**：模型一次能"记住"的最大 Token 数。类似 `ArrayList` 的容量——超过容量，最早的内容会被"挤出"。GPT-4 是 128K，Claude 3.5 是 200K，国产模型如 GLM 已达 1M。
- **温度（Temperature）**：控制输出随机性的参数，范围 0~2。温度=0 时几乎确定性输出（每次都一样），温度越高输出越发散。类似 `Random(seed)` ——温度低相当于固定种子，温度高相当于随机种子。

#### Java 工程中的应用场景

1. **智能客服**：用 LLM 替代规则引擎处理用户咨询。Java 后端通过 HTTP 调用 LLM API，将用户问题 + 系统提示词发送给模型，返回自然语言回复。
2. **代码审查助手**：将 Git Diff 发给 LLM，让它审查代码变更中的潜在问题。Java 工程师可以在 CI/CD 流水线中集成。
3. **数据清洗与抽取**：用 LLM 从非结构化文本（邮件、工单）中抽取结构化字段，输出 JSON 供 Java 业务系统消费。

```java
// Java 调用 LLM API 的基本模式（伪代码）
public class LlmClient {
    private final HttpClient httpClient;
    private final String apiKey;
    private final String baseUrl;

    public String chat(String systemPrompt, String userMessage) {
        var requestBody = Map.of(
            "model", "gpt-4",
            "messages", List.of(
                Map.of("role", "system", "content", systemPrompt),
                Map.of("role", "user", "content", userMessage)
            ),
            "temperature", 0.3  // 低温度保证稳定性
        );

        var request = HttpRequest.newBuilder()
            .uri(URI.create(baseUrl + "/v1/chat/completions"))
            .header("Authorization", "Bearer " + apiKey)
            .header("Content-Type", "application/json")
            .POST(HttpRequest.BodyPublishers.ofString(
                objectMapper.writeValueAsString(requestBody)))
            .build();

        var response = httpClient.send(request, BodyHandlers.ofString());
        // 解析 response.body() 中的 choices[0].message.content
        return parseContent(response.body());
    }
}
```

#### 常见面试题

> **Q：LLM 的"下一个 Token 预测"机制这么简单，为什么能产生看似复杂的推理能力？**

**参考答案**：

"下一个 Token 预测"看似简单，但在海量数据上训练后，模型为了 minimizing 预测误差，被迫学习到了文本背后的模式、逻辑和知识。这就像一个人如果要把所有考试题的答案都"预测"对，他不得不真正理解知识点。

具体来说有三层原因：

1. **规模涌现（Emergent Abilities）**：当模型参数量和训练数据量越过某个阈值（通常认为 10B 参数以上），会出现小模型不具备的能力——如多步推理、指令遵循。这不是设计出来的，而是训练过程中"涌现"的。
2. **自注意力机制**：Transformer 的 Self-Attention 让模型在处理每个 Token 时，能动态关注输入中的所有其他 Token。这意味着模型不是逐词处理，而是同时看全局，因此能捕捉长距离依赖关系（如"如果...那么..."这种逻辑链）。
3. **思维链效应**：当模型生成中间推理步骤（Chain-of-Thought）时，每个中间 Token 都成为后续预测的上下文，相当于给模型"扩展了工作记忆"。这就是为什么让模型"一步步想"能显著提升推理准确率。

---

### 知识点 2：什么是 AI Agent

#### 概念解释

**通俗解释**：如果你直接问 LLM "帮我查下明天的天气"，它没法查——它只能根据训练数据"猜"。Agent 就是给 LLM 加上了"手和脚"：能自己决定要不要用工具、用什么工具、怎么用，然后根据工具返回的结果继续思考，直到完成任务。就像你给一个聪明的实习生配了一台电脑和各种软件账号，他能自己决定用搜索引擎查资料、用 Excel 算数据、用邮件发结果。

**专业定义**：AI Agent 是一个以 LLM 为"大脑"、具备**自主感知→推理→行动→观察**循环的系统。与普通的 LLM 对话不同，Agent 能够：

- **自主决策**：根据任务目标，自己决定下一步做什么（而不是人工编排流程）
- **工具使用**：调用外部工具（API、数据库、搜索引擎）获取信息或执行操作
- **循环执行**：根据工具返回的结果，调整策略并继续执行，直到任务完成
- **状态管理**：维护执行过程中的上下文和记忆

**Agent 与普通 LLM 调用的核心区别**：

```
普通 LLM 调用：
  用户提问 → LLM → 回答（一问一答，单轮）

Agent：
  用户给任务 → LLM 思考 → 调用工具A → 观察结果
                        → LLM 再思考 → 调用工具B → 观察结果
                        → LLM 再思考 → 任务完成 → 返回最终结果
  （多轮自主循环）
```

**Java 类比**：普通 LLM 调用像 `Math.random()`——调一次返回一个值。Agent 像 `while(!taskDone) { action = think(context); result = execute(action); context += result; }`——一个自主循环的状态机。

#### Java 工程中的应用场景

1. **企业知识库助手**：Agent 接收用户问题 → 自主决定搜索哪些知识库 → 检索 → 阅读结果 → 如果不够再搜索 → 综合多轮结果给出答案。Java 后端负责管理 Agent 的执行循环和工具注册。
2. **自动化运维 Agent**：接收告警 → Agent 分析日志 → 调用诊断工具 → 查询监控数据 → 给出修复建议或自动执行修复脚本。
3. **数据分析 Agent**：用户说"分析上个月销售下降的原因" → Agent 自主查询数据库 → 调用统计工具 → 生成图表 → 撰写分析报告。

```java
// Agent 核心循环的 Java 骨架（概念演示）
public class Agent {
    private final LlmClient llm;
    private final Map<String, Tool> tools;  // 注册的工具
    private final List<Message> conversation = new ArrayList<>();
    private static final int MAX_ITERATIONS = 10;  // 防死循环

    public String run(String task) {
        conversation.add(new Message("user", task));

        for (int i = 0; i < MAX_ITERATIONS; i++) {
            // 1. LLM 思考：决定下一步做什么
            LlmResponse response = llm.chat(conversation, tools.keySet());

            // 2. 判断：任务完成还是需要调用工具？
            if (response.isFinished()) {
                return response.getContent();  // 返回最终结果
            }

            // 3. 执行工具调用
            if (response.hasToolCall()) {
                String toolName = response.getToolName();
                String toolArgs = response.getToolArgs();
                String result = tools.get(toolName).execute(toolArgs);

                // 4. 将工具结果加入上下文，继续循环
                conversation.add(new Message("assistant", response.getContent()));
                conversation.add(new Message("tool", result));
            }
        }
        return "任务未在规定步数内完成";
    }
}
```

#### 常见面试题

> **Q：Agent 和传统的工作流引擎（如 Activiti / Camunda）有什么本质区别？什么时候该用 Agent，什么时候该用工作流？**

**参考答案**：

**本质区别在于"谁决定下一步做什么"：**

- **工作流引擎**：流程是**预定义**的。每个节点的执行条件、分支逻辑、流转规则都是开发者在 BPMN/XML 中写死的。运行时引擎按规则流转，不存在"不确定性"。适合流程固定、规则明确的场景。
- **Agent**：流程是**动态生成**的。LLM 根据当前上下文自主决定下一步调用什么工具、是否需要补充信息、任务是否完成。流程不是预定义的，而是"涌现"的。适合流程不确定、需要灵活决策的场景。

**选择标准**：

| 维度    | 工作流引擎         | Agent           |
| ----- | ------------- | --------------- |
| 流程确定性 | 流程固定，每次走相同路径  | 流程动态，每次可能不同     |
| 决策方式  | 规则引擎 / 条件表达式  | LLM 推理          |
| 可预测性  | 高（100%确定）     | 低（LLM 有随机性）     |
| 适用场景  | 审批流、订单流转、报销流程 | 开放式问答、数据分析、研究任务 |
| 成本    | 低（规则计算）       | 高（每次推理调用 LLM）   |

**最佳实践是混合架构**：用工作流引擎管理"必须确定的流程骨架"（如审批节点、超时处理），在需要灵活决策的节点嵌入 Agent。例如：报销审批流程中，用工作流控制流转，但在"审核报销内容是否合规"这个节点用 Agent 做智能判断。

---

### 知识点 3：Prompt Engineering 基础

#### 概念解释

**通俗解释**：Prompt Engineering 就是"怎么跟 LLM 说话才能让它准确理解你要什么"。就像跟不同的人沟通需要不同的方式——有的人你一句话就懂，有的人你需要详细说明背景和要求。LLM 也是如此，同样的问题，不同的提问方式可能得到完全不同质量的结果。

**专业定义**：Prompt Engineering（提示工程）是设计和优化输入给 LLM 的提示文本（Prompt），以获得更准确、更可控输出的系统性方法。核心包括：角色设定、任务描述、约束条件、示例提供（Few-shot）和输出格式规范。

**三种核心 Prompt 模式**：

```
1. Zero-shot（零样本）：
   "请判断这段文本的情感倾向：'今天天气真好'"
   → 直接提问，不给示例

2. Few-shot（少样本）：
   "判断文本情感倾向：
    '今天天气真好' → 积极
    '这部电影太烂了' → 消极
    '下雨了' → 中性
    '服务员态度很差' → ?"
   → 给几个示例，让模型"学会"模式

3. Chain-of-Thought（思维链）：
   "请一步步分析后回答：
    问题：小明有5个苹果，给了小红2个，又买了3个，现在有几个？
    让我们一步步想：
    1. 初始：5个
    2. 给了小红2个：5-2=3个
    3. 买了3个：3+3=6个
    答案：6个"
   → 引导模型展示推理过程，提升复杂推理准确率
```

**Java 类比**：Prompt Engineering 类似于设计 `interface` 的方法签名和 Javadoc——描述越精确，实现者（LLM）越能给出符合预期的结果。Zero-shot 像只给方法名，Few-shot 像给了示例代码，Chain-of-Thought 像给了详细的算法步骤注释。

#### Java 工程中的应用场景

1. **结构化数据抽取**：用 Prompt 指定输出 JSON Schema，让 LLM 从非结构化文本中抽取结构化数据，直接反序列化为 Java 对象。
2. **代码生成**：在 Prompt 中指定 Java 编码规范、框架版本、设计模式，生成可用的 Java 代码。
3. **日志分析**：用 Few-shot Prompt 教 LLM 识别异常日志模式，输出分类结果。

```java
// Prompt 模板管理的 Java 实践
public class PromptTemplate {
    // System Prompt：设定角色和全局约束
    public static final String DATA_EXTRACTION_SYSTEM = """
        你是一个数据抽取专家。你的任务是从非结构化文本中抽取结构化信息。

        规则：
        1. 严格按照指定的 JSON Schema 输出，不要添加额外字段
        2. 如果信息不存在，对应字段填 null，不要编造
        3. 日期格式统一为 yyyy-MM-dd
        4. 金额统一为分（整数），如 12.34 元 → 1234

        输出格式：
        {"name": "string|null", "date": "string|null", "amount": "integer|null"}
        """;

    // Few-shot 示例
    public static final String FEW_SHOT_EXAMPLES = """
        示例1：
        输入：张三于2024年3月15日消费了45.67元
        输出：{"name": "张三", "date": "2024-03-15", "amount": 4567}

        示例2：
        输入：李四昨天买了个东西
        输出：{"name": "李四", "date": null, "amount": null}
        """;

    public String buildPrompt(String userInput) {
        return DATA_EXTRACTION_SYSTEM + "\n\n" + FEW_SHOT_EXAMPLES + "\n\n输入：" + userInput;
    }
}
```

#### 常见面试题

> **Q：Few-shot Prompt 中，示例的数量、顺序和选择对结果有什么影响？实际工程中应该怎么优化？**

**参考答案**：

**数量的影响**：研究表明，示例数量从 0 增加到 3-5 个时，效果提升明显；但继续增加（如 10+），收益递减且增加 Token 成本。一般 3-5 个 Few-shot 示例是性价比最高的区间。

**顺序的影响**：这是一个容易被忽略的问题。LLM 存在**近因效应（Recency Bias）**——排在最后的示例对输出影响最大。如果示例顺序是 [积极, 消极, 中性, 积极]，模型更倾向于输出"积极"。实际工程中应**打乱示例顺序**或按**与当前输入最相似的示例排在最后**。

**选择的影响**：示例应该覆盖边界情况（edge case），而不是只给典型 case。如果只给简单示例，模型遇到复杂输入时表现会下降。最佳实践是使用**语义检索动态选择 Few-shot 示例**——根据当前输入，从示例库中检索最相似的 3-5 个作为 Few-shot，而不是用固定示例。

**工程优化建议**：

1. **动态 Few-shot**：用 Embedding 检索与当前输入最相似的示例，而非固定示例
2. **示例平衡**：如果做分类任务，各类别的示例数量应平衡，避免模型偏向多数类
3. **示例验证**：每次修改 Prompt 后，用测试集评估效果，而非靠直觉
4. **版本管理**：Prompt 应纳入版本控制（Git），像管理代码一样管理 Prompt

---

## 三、动手练习（20-40 分钟）

### 练习目标：用 Java 调用 LLM API 并体验三种 Prompt 模式

#### 准备工作

1. 选择一个 LLM API 提供商（任选其一）：
   - OpenAI 兼容接口（如 OpenAI、DeepSeek、智谱 GLM 等）
   - 本地 Ollama（免费，适合练习）
2. 如果用 Ollama（推荐新手）：
   ```bash
   # 安装 Ollama 后
   ollama pull qwen2.5:7b    # 拉取模型
   ollama serve               # 启动服务（默认 localhost:11434）
   ```

#### 练习任务

创建一个 Java 项目，完成以下 3 个任务：

**任务 1（10 分钟）：实现基础 LLM 调用**

用 Java HttpClient 调用 LLM API，发送一条消息并打印响应。

```java
// 你需要补全这个类
public class LlmBasics {

    // TODO: 实现 callLlm 方法
    // - 构建 HTTP 请求（POST + JSON body）
    // - body 包含 model, messages, temperature
    // - 发送请求并解析响应
    public String callLlm(String systemPrompt, String userMessage, double temperature) {
        // 你的代码 here
        return "";
    }

    public static void main(String[] args) {
        var client = new LlmBasics();

        // 测试：让 LLM 解释什么是 Agent
        String result = client.callLlm(
            "你是一个技术老师，用通俗易懂的语言解释技术概念。",
            "什么是 AI Agent？请用 3 句话解释。",
            0.3
        );
        System.out.println(result);
    }
}
```

**任务 2（15 分钟）：对比三种 Prompt 模式的效果**

对同一个任务"判断客户评价的情感倾向"，分别用 Zero-shot、Few-shot、Chain-of-Thought 三种方式编写 Prompt，调用 LLM，对比输出的质量和准确度。

```java
public class PromptComparison {

    // TODO: 实现三种 Prompt
    public String zeroShot(String review) {
        // 直接让 LLM 判断情感
        return "";
    }

    public String fewShot(String review) {
        // 提供 3 个示例后让 LLM 判断
        // 示例：好评 → 积极，差评 → 消极，中性评价 → 中性
        return "";
    }

    public String chainOfThought(String review) {
        // 让 LLM 先分析评价中的关键词，再判断情感
        return "";
    }

    // 测试用例
    public static void main(String[] args) {
        var pc = new PromptComparison();
        String[] reviews = {
            "这个产品做工精细，物流也很快，非常满意！",
            "包装破损严重，客服态度恶劣，再也不买了",
            "东西一般吧，不值这个价格，但也不算太差"
        };

        for (String review : reviews) {
            System.out.println("=== 评价：" + review + " ===");
            System.out.println("Zero-shot: " + pc.zeroShot(review));
            System.out.println("Few-shot:  " + pc.fewShot(review));
            System.out.println("CoT:       " + pc.chainOfThought(review));
            System.out.println();
        }
    }
}
```

**任务 3（10 分钟）：结构化输出**

编写一个 Prompt，让 LLM 从一段非结构化文本中抽取结构化信息，输出 JSON 格式，并在 Java 中解析为对象。

```java
public record OrderInfo(String customerName, String date, Integer amountInCents) {}

public class StructuredExtraction {
    // TODO: 实现 extract 方法
    // - 设计 System Prompt 指定 JSON 输出格式
    // - 调用 LLM
    // - 用 Jackson 解析 JSON 为 OrderInfo 对象
    // - 处理解析失败的情况
    public OrderInfo extract(String text) {
        // 你的代码 here
        return null;
    }

    public static void main(String[] args) {
        var se = new StructuredExtraction();
        String text = "王五在2024年6月1日下单购买了一台笔记本电脑，花费6999元";

        OrderInfo info = se.extract(text);
        System.out.println("客户：" + info.customerName());
        System.out.println("日期：" + info.date());
        System.out.println("金额（分）：" + info.amountInCents());
    }
}
```

#### 练习验收标准

- [ ] 能成功调用 LLM API 并获得响应
- [ ] 三种 Prompt 模式的输出有可观察的差异
- [ ] 结构化输出能正确解析为 Java 对象
- [ ] 对温度参数变化有直观感受（试试 temperature=0 vs temperature=1.0）

---

## 四、小测验（3 题）

请回答以下 3 道题，我会根据你的回答决定下一步教学策略。

---

### 题目 1

一个 Java 方法接收用户输入并调用 LLM。你发现同样的输入，每次调用返回的结果都不同。以下哪个参数最可能是原因？应该如何设置才能让结果尽可能稳定？

A. `top_p` 设为 0.1 导致采样范围太窄  
B. `temperature` 设为 1.0 导致输出随机性过高  
C. `max_tokens` 设得太小导致截断  
D. `frequency_penalty` 设为 0 导致重复

---

### 题目 2

你的 Agent 需要从用户邮件中抽取订单信息（客户名、订单号、金额、日期）。以下哪种 Prompt 策略最适合这个场景？为什么？

A. Zero-shot：直接告诉 LLM "请抽取邮件中的订单信息"  
B. Few-shot：给 3 个邮件抽取示例后让 LLM 处理新邮件  
C. Chain-of-Thought：让 LLM 先分析邮件结构再抽取  
D. 先用 Few-shot 做抽取，再用 CoT 做验证

---

### 题目 3

以下 Java 代码是 Agent 核心循环的简化版。其中有一个**关键的工程缺陷**，在生产环境中可能导致严重问题。请指出是什么缺陷，以及如何修复。

```java
public String run(String task) {
    conversation.add(new Message("user", task));

    while (true) {  // ← 注意这里
        LlmResponse response = llm.chat(conversation, tools.keySet());

        if (response.isFinished()) {
            return response.getContent();
        }

        if (response.hasToolCall()) {
            String result = tools.get(response.getToolName()).execute(response.getToolArgs());
            conversation.add(new Message("tool", result));
        }
    }
}
```

---

## 五、学习策略说明

请回答以上 3 道小测题（可以直接回复选项 + 简要理由）。

根据你的回答，我会按以下策略调整：

- **3 题全对**：基础概念已掌握，明天进入 Day 2（Token / 上下文窗口 / API 调用原理）
- **答对 2 题**：基本掌握，明天会穿插一个复习点 + 新内容
- **答对 1 题或更少**：需要复习，明天会从不同角度重新讲解今天的内容，并安排针对性练习

---

## 六、学习进度记录

```
【学习进度记录】
当前天数：Day 1 / 25
今日日期：2026-08-07
学习主题：LLM 基础概念 + Agent 核心概念 + Prompt Engineering 基础
掌握状态：待评估（取决于小测成绩）

已学知识点：
- [x] Day 1: LLM 基础（Token / 上下文窗口 / 温度参数 / 自注意力机制）
- [x] Day 1: Agent 核心概念（感知→推理→行动→记忆循环 / 与普通 LLM 调用的区别 / 与工作流引擎对比）
- [x] Day 1: Prompt Engineering（Zero-shot / Few-shot / Chain-of-Thought / 示例选择策略）

待学路线：
- [ ] Day 2: Token / 上下文窗口 / 温度参数深入 + API 调用原理
- [ ] Day 3: Agent 架构全景：感知→推理→行动→记忆循环
- [ ] Day 4-7: RAG 检索增强生成
- [ ] Day 8-10: 工具调用与 MCP 协议
- [ ] Day 11-13: 记忆系统设计
- [ ] Day 14-16: 规划（ReAct / Plan-and-Execute / Reflexion）
- [ ] Day 17-19: 工作流编排
- [ ] Day 20-22: 多 Agent 协作
- [ ] Day 23-25: 评估与生产部署

下次对话请粘贴以上进度记录，我会据此继续教学。
```

---

> **提示**：请回答 3 道小测题后，将「学习进度记录」内容保存。下次学习时粘贴该记录，我就能从正确位置继续。
