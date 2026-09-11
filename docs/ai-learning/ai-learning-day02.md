# 大模型 Agent 学习路线 — 第 2 天

> 日期：2026-08-07 | 面向 Java 工程师 | 每日投入约 60 分钟

---

## 一、学习进度回顾

**Day 1 小测成绩：3/3 全对** ✅

已掌握知识点：
- LLM 基础概念（Token / 上下文窗口 / 温度参数 / 自注意力机制 / 涌现能力）
- Agent 核心概念（感知→推理→行动→记忆循环 / 与工作流引擎对比）
- Prompt Engineering 基础（Zero-shot / Few-shot / Chain-of-Thought）

**今日主题**：Token 与上下文窗口的工程含义 + LLM API 调用原理 + 采样参数调优

---

## 二、今日 3 个知识点（Day 2）

---

### 知识点 1：Token 与上下文窗口的工程含义

#### 概念解释

**通俗解释**：Token 是 LLM 的"计价单位和消化单位"。就像去自助餐厅，按"盘"收费，每盘能装的东西有限——Token 就是那个"盘"。上下文窗口就是你的"餐桌大小"，摆满了就放不下新菜了。作为 Java 工程师，你需要关心两件事：**这顿饭花多少钱**（Token 计费）和**桌子够不够大**（上下文窗口管理）。

**专业定义**：

- **Token**：LLM 处理文本的最小单位，由分词器（Tokenizer）将文本切分得到。Token 不等于字符也不等于单词，而是介于两者之间。**所有 LLM API 都按 Token 计费**——输入 Token 和输出 Token 分别计价，输出通常贵 3-4 倍。
- **上下文窗口（Context Window）**：模型单次调用能处理的最大 Token 数（输入+输出总和）。超出窗口的内容会被截断或报错。
- **Token 溢出（Context Overflow）**：当输入 Token 超过窗口大小时，不同模型行为不同——有的报错拒绝处理，有的自动截断最早的内容（类似 `LinkedList.removeFirst()`）。

**关键数据（2026 年现状）**：

| 模型 | 上下文窗口 | 输入价格(每1M Token) | 输出价格(每1M Token) |
|------|-----------|---------------------|---------------------|
| GPT-4o | 128K | $2.5 | $10 |
| Claude 3.5 Sonnet | 200K | $3 | $15 |
| GLM-4-Plus | 128K | ¥5 | ¥50 |
| DeepSeek-V3 | 128K | ¥1 | ¥2 |
| Qwen2.5-72B | 128K | ¥4 | ¥12 |

**Java 工程师必须建立的直觉**：
- 1 个中文字 ≈ 1.5-2 Token
- 1 个英文单词 ≈ 1.3 Token
- 1 行 Java 代码（约 40 字符）≈ 15-20 Token
- 1 个完整 Java 类（100 行）≈ 1500-2000 Token
- 一次 Agent 对话（10 轮交互）≈ 3000-8000 Token

#### Java 工程中的应用场景

1. **成本预估与预算控制**：在调用 LLM 前预估 Token 数，判断是否超出预算。对 B 端产品尤其重要——每个用户的每次调用都在烧钱。
2. **上下文窗口管理**：Agent 多轮对话时，历史消息不断累积，必须主动管理上下文，否则要么报错要么早期消息被丢失。
3. **文档分块处理**：处理长文档时，按 Token 数（而非字符数）分块，确保每块不超过模型窗口限制。

```java
// Token 预估与预算控制的 Java 实现
public class TokenBudgetManager {
    private final int maxContextTokens;      // 模型上下文窗口
    private final int reservedOutputTokens;   // 预留输出空间
    private final Tokenizer tokenizer;        // 分词器

    // 粗略预估（精确预估需调用 tokenizer）
    public int estimateTokens(String text) {
        // 中文：约 1.5 Token/字；英文：约 1.3 Token/单词
        int chineseChars = countChineseChars(text);
        int englishWords = countEnglishWords(text);
        int codeChars = text.length() - chineseChars - estimateEnglishCharCount(text);
        return (int)(chineseChars * 1.5 + englishWords * 1.3 + codeChars * 0.3);
    }

    // 检查是否会超出上下文窗口
    public BudgetCheckResult checkBudget(List<Message> conversation, String newInput) {
        int usedTokens = conversation.stream()
            .mapToInt(m -> estimateTokens(m.content()))
            .sum();
        int inputTokens = estimateTokens(newInput);
        int totalInput = usedTokens + inputTokens;
        int available = maxContextTokens - reservedOutputTokens;

        if (totalInput > available) {
            // 需要裁剪历史消息
            int tokensToFree = totalInput - available;
            return BudgetCheckResult.needsTrim(tokensToFree);
        }
        return BudgetCheckResult.ok();
    }

    // 成本预估
    public BigDecimal estimateCost(int inputTokens, int outputTokens) {
        BigDecimal inputCost = BigDecimal.valueOf(inputTokens)
            .divide(BigDecimal.valueOf(1_000_000))
            .multiply(inputPricePerMillion);
        BigDecimal outputCost = BigDecimal.valueOf(outputTokens)
            .divide(BigDecimal.valueOf(1_000_000))
            .multiply(outputPricePerMillion);
        return inputCost.add(outputCost);
    }
}
```

#### 常见面试题

> **Q：Agent 在多轮对话中，上下文不断增长，最终会超出窗口限制。请说明 3 种上下文管理策略，并分析各自的优缺点和适用场景。**

**参考答案**：

**策略一：滑动窗口（Sliding Window）**

保留最近 N 轮对话，丢弃最早的。类似 `LinkedList` 保持固定大小，新增时移除最旧的。

- 优点：实现简单，Token 消耗可控
- 缺点：丢失早期上下文，如果用户在第 1 轮说了重要约束，第 10 轮可能被遗忘
- 适用：短对话场景（客服问答、单次任务）

**策略二：摘要压缩（Summarization）**

当上下文接近窗口限制时，用 LLM 对历史对话生成摘要，用摘要替代原始对话。

```
原始对话（5000 Token） → LLM 摘要 → 摘要（800 Token） → 替换原始对话
```

- 优点：保留了关键信息，大幅节省 Token
- 缺点：摘要本身有 LLM 调用成本；摘要可能丢失细节；多次摘要会产生"信息衰减"（摘要的摘要的摘要）
- 适用：长对话场景（多轮谈判、复杂任务协作）

**策略三：检索式记忆（Retrieval-Based Memory）**

将所有历史对话存入向量数据库，每次调用 LLM 前，用当前输入检索最相关的历史片段，只将相关片段加入上下文。

```
所有历史 → 向量化存储 → 当前问题检索 → 取 Top-K 相关片段 → 拼入上下文
```

- 优点：理论上无信息丢失；只取相关信息，Token 效率高
- 缺点：实现复杂；依赖检索质量；检索不到的信息等于丢失
- 适用：长期记忆场景（用户助理、跨会话记忆）

**工程最佳实践**：三种策略组合使用——最近 3 轮用滑动窗口保留原文，更早的用摘要压缩，超长跨会话的用检索式记忆。

---

### 知识点 2：LLM API 调用原理与 Java 工程实践

#### 概念解释

**通俗解释**：调用 LLM API 看起来就像调一个普通的 RESTful 接口——发 JSON 请求，收 JSON 响应。但和调用普通业务 API 有三个关键区别：**响应慢**（1-30 秒 vs 毫秒级）、**可能失败**（超时、限流、内容审核拒绝）、**支持流式**（边生成边返回，像打字机一样）。如果不做好这三点的工程处理，生产环境会频繁出问题。

**专业定义**：LLM API 调用的核心工程考量包括：

1. **流式响应（Streaming）**：LLM 生成 Token 是逐个产生的，API 支持 Server-Sent Events（SSE）流式返回，前端可以实时显示"打字机效果"。非流式模式下，用户要等全部生成完才看到结果，体验差。

2. **重试策略（Retry Strategy）**：LLM API 失败率高——网络抖动、服务端限流（429）、模型超载（500/503）。必须有指数退避重试机制，但**不是所有错误都该重试**：
   - 429（限流）→ 重试（等一会就好）
   - 500/502/503（服务端错误）→ 重试
   - 400（请求格式错误）→ **不重试**（重试也没用）
   - 401（认证失败）→ **不重试**（检查 API Key）

3. **超时控制（Timeout Control）**：LLM 响应慢，但再慢也有上限。必须设置连接超时和读取超时，避免请求挂死占用线程池。

4. **并发控制（Concurrency Control）**：LLM API 有 RPM（每分钟请求数）和 TPM（每分钟 Token 数）限制。Java 侧需用令牌桶或信号量控制并发。

**Java 类比**：普通 API 调用像 `@Async` 异步任务，失败直接重试。LLM API 调用像调用一个"慢且不稳定的外部服务"——需要 Resilience4j/Hystrix 那样的熔断、限流、重试机制。

#### Java 工程中的应用场景

1. **生产级 LLM 客户端**：封装 HTTP 调用、重试、超时、流式解析、错误处理，供业务代码使用。
2. **Agent 执行引擎**：Agent 循环中每次调用 LLM 都需要健壮的错误处理，一个调用失败不能让整个 Agent 崩溃。
3. **批量处理管道**：批量调用 LLM 处理数据时，需要并发控制 + 限流 + 失败队列。

```java
// 生产级 LLM 客户端的 Java 实现
public class ProductionLlmClient {
    private final HttpClient httpClient;
    private final RateLimiter rateLimiter;      // RPM 限流
    private final CircuitBreaker circuitBreaker; // 熔断器
    private final Retry retry;                   // 重试策略

    // 非流式调用（带重试 + 限流 + 熔断）
    public LlmResponse chat(ChatRequest request) {
        return CircuitBreaker.decorateSupplier(circuitBreaker,
            RateLimiter.decorateSupplier(rateLimiter,
                Retry.decorateSupplier(retry, () -> {
                    return doChat(request);
                })
            )
        ).get();
    }

    private LlmResponse doChat(ChatRequest request) {
        var httpRequest = buildHttpRequest(request, false);
        try {
            var response = httpClient.send(httpRequest, BodyHandlers.ofString());
            return handleResponse(response);
        } catch (HttpTimeoutException e) {
            throw new LlmTimeoutException("LLM 调用超时", e);
        } catch (IOException e) {
            throw new LlmNetworkException("网络错误", e);
        }
    }

    // 流式调用（SSE）
    public Flux<String> chatStream(ChatRequest request) {
        // 设置 stream: true
        request.setStream(true);
        var httpRequest = buildHttpRequest(request, true);

        return Flux.create(sink -> {
            httpClient.sendAsync(httpRequest, BodyHandlers.ofLines())
                .thenAccept(response -> {
                    response.body()
                        .filter(line -> line.startsWith("data: "))
                        .map(line -> line.substring(6))  // 去掉 "data: " 前缀
                        .takeWhile(data -> !data.equals("[DONE]"))
                        .forEach(data -> {
                            String content = parseStreamChunk(data);
                            if (content != null) sink.next(content);
                        });
                    sink.complete();
                });
        });
    }

    // 错误分类处理
    private LlmResponse handleResponse(HttpResponse<String> response) {
        return switch (response.statusCode()) {
            case 200 -> parseSuccessResponse(response.body());
            case 429 -> throw new LlmRateLimitException("请求过于频繁，请稍后重试");
            case 401 -> throw new LlmAuthException("API Key 无效");
            case 400 -> throw new LlmBadRequestException("请求格式错误: " + response.body());
            case 500, 502, 503 -> throw new LlmServerException("服务端错误: " + response.statusCode());
            default -> throw new LlmUnknownException("未知错误: " + response.statusCode());
        };
    }
}

// 重试策略配置（指数退避）
public class LlmRetryConfig {
    public static Retry createRetry() {
        return Retry.of("llm-client", RetryConfig.custom()
            .maxAttempts(3)                           // 最多重试 3 次
            .intervalFunction(IntervalFunction.ofExponentialBackoff(
                Duration.ofMillis(1000),  // 初始间隔 1 秒
                2.0                        // 指数因子
            ))
            .retryOnException(e -> shouldRetry(e))     // 只重试可恢复的错误
            .build());
    }

    private static boolean shouldRetry(Throwable e) {
        if (e instanceof LlmRateLimitException) return true;   // 限流 → 重试
        if (e instanceof LlmServerException) return true;      // 服务端错误 → 重试
        if (e instanceof LlmTimeoutException) return true;     // 超时 → 重试
        return false;  // 400/401 等不重试
    }
}
```

#### 常见面试题

> **Q：在设计 Agent 的 LLM 调用层时，如何平衡"响应速度"和"可靠性"？流式响应和非流式响应各自适合什么场景？**

**参考答案**：

**平衡响应速度和可靠性的核心原则：区分场景，分层处理。**

**流式 vs 非流式的选择**：

| 场景 | 推荐模式 | 原因 |
|------|---------|------|
| 用户对话（聊天界面） | 流式 | 首字延迟 < 1秒，用户体验好；用户可以随时中断 |
| Agent 内部推理 | 非流式 | Agent 需要完整结果才能继续决策，流式无意义且增加复杂度 |
| 工具调用决策 | 非流式 | 需要完整的 JSON 结构才能解析工具调用，流式解析容易出错 |
| 长文本生成（报告） | 流式 | 减少用户等待焦虑，可以边生成边展示 |
| 批量数据处理 | 非流式 | 批量场景追求吞吐量而非单次延迟 |

**可靠性策略分层**：

1. **网络层**：连接超时 5 秒，读取超时 60 秒（LLM 慢，不能太短）
2. **重试层**：指数退避重试 3 次，只对 429/500/502/503/超时 重试
3. **熔断层**：连续失败 5 次触发熔断，30 秒后半开探测
4. **降级层**：主模型不可用时降级到备用模型（如 GPT-4 降级到 GPT-3.5）
5. **缓存层**：相同输入缓存结果（适合确定性输出，temperature=0 的场景）

**关键认知**：Agent 场景下，LLM 调用通常用**非流式**——因为 Agent 需要完整结果来决策下一步。流式主要面向"直接给用户看"的场景。但流式有一个隐藏优势：**可以提前检测到错误**——如果流式返回一开始就报错，可以立即重试，而不必等全部生成完才发现失败。

---

### 知识点 3：采样参数的工程调优

#### 概念解释

**通俗解释**：LLM 生成文本时，每一步都在"从一堆候选词里选一个"。采样参数就是控制"怎么选"的规则。temperature 控制"敢不敢冒险"，top_p 控制"从多少候选里选"，top_k 控制"最多考虑几个候选"。调好这三个参数，能让模型输出在你的"创造性"和"准确性"之间找到平衡点。

**专业定义**：LLM 生成每个 Token 时，先计算所有候选 Token 的概率分布，然后根据采样参数从这个分布中选出一个 Token。核心参数：

1. **Temperature（温度）**：控制概率分布的"陡峭程度"。
   - temperature → 0：概率分布变尖锐，几乎总是选概率最高的 Token（确定性）
   - temperature → 1：保持原始概率分布
   - temperature → 2：概率分布变平坦，低概率 Token 也有机会被选中（随机性）
   - **公式**：`p_i = softmax(logit_i / temperature)`

2. **Top-p（核采样 / Nucleus Sampling）**：只从累积概率达到 p 的最小 Token 集合中采样。
   - top_p=0.9：取概率最高的若干 Token，使它们的累积概率达到 0.9，然后在这个集合中按概率采样
   - top_p=1.0：所有 Token 都参与采样（等同于只用 temperature）
   - **作用**：过滤掉概率极低的"噪音 Token"

3. **Top-k**：只从概率最高的 k 个 Token 中采样。
   - top_k=40：只考虑概率最高的 40 个 Token
   - top_k=1：等同于 greedy decoding（总是选最高概率）

4. **Frequency Penalty / Presence Penalty**：惩罚已出现过的 Token，减少重复。
   - frequency_penalty：按出现次数惩罚（出现越多越不想再选）
   - presence_penalty：按是否出现过惩罚（出现过就不想再选）

**参数组合的工程建议**：

| 场景 | temperature | top_p | top_k | penalty | 说明 |
|------|-------------|-------|-------|---------|------|
| 代码生成 | 0~0.2 | 0.9 | - | 0 | 需要准确，不要创造性 |
| 数据抽取/分类 | 0 | 1.0 | - | 0 | 完全确定性 |
| 创意写作 | 0.7~0.9 | 0.95 | - | 0.3 | 需要创造性 |
| 客服对话 | 0.3~0.5 | 0.9 | - | 0.2 | 平衡稳定和自然 |
| Agent 推理 | 0~0.3 | 0.9 | - | 0 | 推理需要准确 |
| 长文本生成 | 0.5~0.7 | 0.92 | - | 0.5 | 防止重复 |

**Java 类比**：采样参数就像 `Random` 的配置——temperature 控制随机种子范围，top_p/top_k 控制候选池大小。Temperature=0 类似 `Random(固定种子)`，temperature=2 类似 `Random(每次新种子)`。

#### Java 工程中的应用场景

1. **多场景参数路由**：根据任务类型自动选择参数组合，而非全场景用一套参数。
2. **A/B 测试参数优化**：对不同参数组合做 A/B 测试，找到最优配置。
3. **参数动态调整**：Agent 在不同阶段使用不同参数——规划阶段用低温度（求准），生成阶段用中等温度（求自然）。

```java
// 参数路由的 Java 实现
public class LlmParameterRouter {

    public ChatRequest buildRequest(TaskType taskType, String prompt) {
        return switch (taskType) {
            case CODE_GENERATION -> ChatRequest.builder()
                .model("gpt-4")
                .temperature(0.1)
                .topP(0.9)
                .frequencyPenalty(0.0)
                .presencePenalty(0.0)
                .build();

            case DATA_EXTRACTION -> ChatRequest.builder()
                .model("gpt-4")
                .temperature(0.0)   // 完全确定性
                .topP(1.0)
                .responseFormat("json_object")  // 强制 JSON 输出
                .build();

            case CREATIVE_WRITING -> ChatRequest.builder()
                .model("gpt-4")
                .temperature(0.8)
                .topP(0.95)
                .frequencyPenalty(0.3)
                .presencePenalty(0.3)
                .build();

            case AGENT_REASONING -> ChatRequest.builder()
                .model("gpt-4")
                .temperature(0.2)   // 推理需要准确
                .topP(0.9)
                .build();

            case CONVERSATION -> ChatRequest.builder()
                .model("gpt-4")
                .temperature(0.4)
                .topP(0.9)
                .frequencyPenalty(0.2)
                .build();
        };
    }
}

// Agent 不同阶段的参数策略
public class AgentPhaseParameters {
    // 规划阶段：低温度，确保计划合理
    public ChatRequest forPlanning(String task) {
        return ChatRequest.builder()
            .temperature(0.1)  // 规划要准
            .systemPrompt("你是任务规划专家，请分解任务步骤...")
            .build();
    }

    // 执行阶段：中等温度，允许灵活处理
    public ChatRequest forExecution(String step) {
        return ChatRequest.builder()
            .temperature(0.3)  // 执行可以稍灵活
            .systemPrompt("请执行以下步骤...")
            .build();
    }

    // 总结阶段：低温度，确保准确总结
    public ChatRequest forSummary(String result) {
        return ChatRequest.builder()
            .temperature(0.2)  // 总结要准
            .systemPrompt("请准确总结以下内容...")
            .build();
    }
}
```

#### 常见面试题

> **Q：temperature 和 top_p 都能控制输出的随机性，它们有什么区别？如果同时设置，以哪个为准？**

**参考答案**：

**本质区别**：

- **temperature**：改变概率分布的**形状**。高温把分布"压平"（所有 Token 概率接近），低温把分布"拉尖"（高概率 Token 概率更高）。它影响**所有 Token** 的相对概率。
- **top_p**：不改变概率分布，而是**截断候选集**。只保留累积概率达到 p 的最小 Token 集合，其余 Token 概率归零。它影响**哪些 Token 有资格被选中**。

**举例**：假设候选 Token 有 [A:0.5, B:0.3, C:0.15, D:0.04, E:0.01]

- temperature=0.5：分布变尖，可能变成 [A:0.7, B:0.2, C:0.08, D:0.015, E:0.005]——A 更可能被选，但 E 仍有微小机会
- top_p=0.8：只保留 [A, B]（0.5+0.3=0.8），C/D/E 直接排除——A 和 B 在归一化后按 0.625/0.375 采样

**同时设置时的处理**：

大多数 API（OpenAI、Anthropic 等）的文档建议：**不要同时调整两个参数**，选一个调整即可。但如果同时设置，执行顺序通常是：

1. 先应用 temperature 调整概率分布
2. 再应用 top_p 截断候选集
3. 在截断后的集合中按调整后的概率采样

**工程建议**：
- 需要确定性 → temperature=0（比 top_p=0.1 更可靠）
- 需要控制"不要选太离谱的词" → top_p=0.9（比 temperature 更精准）
- 需要创造性 → temperature=0.7~1.0 + top_p=0.95
- **不要**同时设 temperature=0 和 top_p=0.1（过度约束，可能导致输出僵硬）

---

## 三、动手练习（20-40 分钟）

### 练习目标：实现一个生产级 LLM 客户端

#### 练习任务

**任务 1（15 分钟）：实现带重试和超时的 LLM 客户端**

基于 Day 1 的基础调用，增加：
- 连接超时 5 秒，读取超时 60 秒
- 指数退避重试（最多 3 次，初始间隔 1 秒）
- 错误分类：429/500/503 重试，400/401 不重试

```java
public class ResilientLlmClient {
    private final HttpClient httpClient;
    private final String apiUrl;
    private final String apiKey;

    // TODO: 实现带重试的 chat 方法
    // 要求：
    // 1. 设置连接超时 5 秒，读取超时 60 秒
    // 2. 失败后指数退避重试（1s → 2s → 4s），最多 3 次
    // 3. 429/500/502/503/超时 → 重试
    // 4. 400/401 → 不重试，直接抛异常
    // 5. 返回成功响应或最后一次错误
    public String chatWithRetry(String prompt) {
        // 你的代码 here
        return "";
    }
}
```

**任务 2（15 分钟）：实现上下文管理器**

实现一个上下文管理器，当对话超出 Token 限制时自动摘要压缩：

```java
public class ContextManager {
    private final int maxTokens;
    private final int summaryThreshold;  // 触发摘要的阈值（如 80%）
    private final LlmClient llm;
    private final List<Message> messages = new ArrayList<>();

    // TODO: 实现 addMessage 方法
    // 要求：
    // 1. 添加消息后检查总 Token 数
    // 2. 超过阈值时，对最早的一半消息生成摘要
    // 3. 用摘要替换原始消息
    // 4. 确保压缩后 Token 数在安全范围内
    public void addMessage(Message message) {
        // 你的代码 here
    }

    // TODO: 实现 getContext 方法
    // 返回当前可用于 LLM 调用的上下文
    public List<Message> getContext() {
        return new ArrayList<>(messages);
    }

    // TODO: 实现 summarize 方法
    // 用 LLM 对历史消息生成摘要
    private String summarize(List<Message> messagesToSummarize) {
        // 你的代码 here
        return "";
    }
}
```

**任务 3（10 分钟）：参数路由实验**

为不同任务类型设计参数组合，实际调用 LLM 对比效果：

```java
public class ParameterExperiment {
    // 用同一个输入，不同参数调用 LLM，对比输出差异
    public void compareParameters(String input) {
        // TODO: 用以下 3 组参数分别调用 LLM，记录输出
        // 参数组1: temperature=0, top_p=1.0  → 确定性输出
        // 参数组2: temperature=0.7, top_p=0.9 → 平衡输出
        // 参数组3: temperature=1.2, top_p=0.95 → 高创造性输出

        // 输入示例："写一句 Java 代码注释，说明什么是依赖注入"
        // 观察 3 组输出的差异（准确性、创造性、重复度）
    }
}
```

#### 练习验收标准

- [ ] 重试机制能正确区分"可重试错误"和"不可重试错误"
- [ ] 上下文管理器能在超出阈值时自动触发摘要
- [ ] 能观察到不同参数组合对输出的实际影响
- [ ] 理解为什么 Agent 推理阶段建议 temperature=0~0.3

---

## 四、小测验（3 题）

请回答以下 3 道题，我会根据你的回答决定下一步教学策略。

---

### 题目 1

你在构建一个 Agent，它需要处理用户上传的 50 页 PDF 文档（约 15 万 Token）。模型上下文窗口是 128K。以下哪种处理方式**不正确**？

A. 将文档分成若干块，每块不超过 100K Token，逐块处理
B. 先用 LLM 对全文生成摘要（约 2000 Token），再基于摘要回答问题
C. 将文档存入向量数据库，用户提问时检索相关段落拼入上下文
D. 直接把 50 页文档全部塞入上下文，让模型自己处理

---

### 题目 2

你的 Agent 在生产环境中频繁出现以下错误：`HTTP 429 Too Many Requests`。以下哪个解决方案**治标不治本**（能临时缓解但不解决根本问题）？

A. 增加重试次数和退避时间
B. 实现请求队列，控制每分钟请求数不超过 RPM 限制
C. 对相同输入的请求做结果缓存
D. 降级使用更便宜、限制更宽松的模型

---

### 题目 3

以下 Java 代码是一个 Agent 的 LLM 调用配置。请指出其中的**参数配置问题**，并说明在什么情况下会导致什么后果。

```java
public ChatRequest buildRequest(String userTask) {
    return ChatRequest.builder()
        .model("gpt-4")
        .temperature(1.5)        // ← 参数1
        .topP(0.1)               // ← 参数2
        .frequencyPenalty(2.0)   // ← 参数3
        .maxTokens(50)           // ← 参数4
        .build();
}
```

---

## 五、学习策略说明

请回答以上 3 道小测题（可以直接回复选项 + 简要理由）。

根据你的回答，我会按以下策略调整：

- **3 题全对**：API 调用与参数调优已掌握，明天进入 Day 3（Agent 架构全景）
- **答对 2 题**：基本掌握，明天会穿插一个复习点 + 新内容
- **答对 1 题或更少**：需要复习，明天会从不同角度重新讲解并提供更多代码示例

---

## 六、学习进度记录

```
【学习进度记录】
当前天数：Day 2 / 25
今日日期：2026-08-07
学习主题：Token与上下文窗口工程含义 + LLM API调用原理 + 采样参数调优
掌握状态：待评估（取决于小测成绩）

已学知识点：
- [x] Day 1: LLM 基础概念（Token / 上下文窗口 / 温度 / 自注意力 / 涌现能力）
- [x] Day 1: Agent 核心概念（感知→推理→行动→记忆循环 / 与工作流引擎对比）
- [x] Day 1: Prompt Engineering（Zero-shot / Few-shot / CoT / 示例选择策略）
- [x] Day 2: Token 工程含义（Token 计费 / 上下文窗口管理 / 三种管理策略：滑动窗口/摘要/检索）
- [x] Day 2: LLM API 调用原理（流式/非流式 / 重试策略 / 超时控制 / 并发控制 / 熔断降级）
- [x] Day 2: 采样参数调优（temperature / top_p / top_k / penalty / 场景参数路由）

待学路线：
- [ ] Day 3: Agent 架构全景：感知→推理→行动→记忆循环
- [ ] Day 4-7: RAG 检索增强生成
- [ ] Day 8-10: 工具调用与 MCP 协议
- [ ] Day 11-13: 记忆系统设计
- [ ] Day 14-16: 规划（ReAct / Plan-and-Execute / Reflexion）
- [ ] Day 17-19: 工作流编排
- [ ] Day 20-22: 多 Agent 协作
- [ ] Day 23-25: 评估与生产部署

间隔复习提醒：
- Day 3 将复习：Prompt Engineering 的 Few-shot 示例选择策略（遗忘风险高）
- Day 5 将复习：Token 上下文管理三策略（遗忘风险中）

下次对话请粘贴以上进度记录，我会据此继续教学。
```

---

> **提示**：请回答 3 道小测题后，将「学习进度记录」内容保存。下次学习时粘贴该记录，我就能从正确位置继续。
