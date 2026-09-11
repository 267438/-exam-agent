# 大模型 Agent 学习路线 — 第 4 天（进入 RAG 阶段）

> 日期：2026-08-31 | 面向 Java 工程师 | 每日投入约 60 分钟
> 阶段：RAG 检索增强生成（Day 4-7，共 4 天）

---

## 一、学习进度回顾

**当前进度**：Day 3 已完成学习（小测未作答，按学习者意愿推进），今日进入 RAG 阶段第 1 天。

**已掌握**：LLM 基础 / Agent 核心概念 / Prompt Engineering / Token 与上下文管理 / API 调用与参数调优 / Agent 架构全景与组件设计

### Day 3 速查卡（30 秒自检，遗忘风险中）

- **工具数量控制在 10-15 个**：超过 20 个 → 分组挂载 / 两级路由（小模型粗分类 + 大模型精细决策）
- **四道终止保险**：最大步数（10-20 步）/ 超时 / 循环检测（连续 3 次相同工具+相同参数）/ 任务完成判断
- **完成判断增强**：结构化完成标志（必选）→ 确定性校验（能 if 判断的不劳烦 LLM）→ 验收条件前置 → 独立验证者

---

## 二、今日 3 个知识点（Day 4）

---

### 知识点 1：Embedding — 文本的"语义指纹"

#### 概念解释

**通俗解释**：Embedding 就是把一段文本变成一串数字（比如 1024 个小数），这串数字是文本的"语义指纹"——**意思相近的文本，指纹也相近**。"怎么退货"和"退款流程是什么"用词完全不同，但它们的向量距离很近；"退货"和"天气"的向量距离很远。这解决了传统搜索的根本痛点：**关键词匹配不懂人话，语义匹配才懂**。

**专业定义**：Embedding（嵌入）是将离散的文本映射到连续高维向量空间的过程。由 Embedding 模型（如 text-embedding-3、BGE、M3E）生成，核心性质：

- **语义相近 → 向量相近**：余弦相似度接近 1
- **语义无关 → 向量正交**：余弦相似度接近 0
- **维度固定**：常见 512 / 768 / 1024 / 1536 维，由模型决定，同一模型生成的向量才能比较
- **不可逆**：无法从向量还原原文（有损压缩），只能比较距离

**关键直觉（Java 工程师版）**：

| 概念 | 传统 Java 世界 | Embedding 世界 |
|------|---------------|----------------|
| 标识 | `hashCode()` / 主键 | 向量（1024 个 float） |
| 匹配方式 | 精确相等 `equals()` | 相似度计算（余弦距离） |
| 查找结构 | HashMap / B+ 树 | ANN 索引（HNSW / IVF） |
| 一致性 | 同类对象 hashCode 规范 | **同一模型**生成的向量才可比 |

**为什么维度高了就能表示语义**：高维空间中"有足够的位置"让相似概念聚簇、不同概念远离。这就像你的政务数据平台里，一个企业用几十个字段（注册地、行业、注册资本、纳税额…）才能完整刻画——每个维度单独看没意义，**组合起来就是语义坐标**。Embedding 是模型自动学出来的"企业画像字段"，只是有 1024 个。

#### Java 工程中的应用场景

1. **企业知识库语义搜索**：把政策文件、办事指南向量化入库，用户问"外资企业落户有什么优惠"能命中写"外商投资奖励办法"的文档——关键词检索做不到。
2. **工单智能分派**：历史工单向量化，新工单进来检索最相似的 3 个历史工单，直接复用解决方案。
3. **去重与聚类**：数据导入时用向量相似度发现"疑似重复"的企业名录（名称写法不同但指向同一实体）。

```java
// Embedding 调用与使用的 Java 实现
public class EmbeddingClient {
    private final HttpClient httpClient;
    private final String apiUrl;
    private final String apiKey;
    private final String model;  // 如 "text-embedding-3-small"

    // 单文本向量化
    public float[] embed(String text) {
        var request = Map.of("model", model, "input", text);
        // POST /v1/embeddings → 返回 {"data": [{"embedding": [0.012, -0.034, ...]}]}
        var response = send(request);
        return parseEmbedding(response);  // float[1024]
    }

    // 批量向量化（生产必用：减少 API 调用次数）
    public List<float[]> embedBatch(List<String> texts) {
        // 单次最多 100 条左右，超了要分批
        // 注意：批量接口通常按总 Token 计费，与单条一致
        var request = Map.of("model", model, "input", texts);
        var response = send(request);
        return parseEmbeddings(response);
    }
}

// 一个最小"语义搜索"实现：内存暴力检索（小数据量可用）
public class InMemorySemanticSearch {
    private final List<Document> docs;
    private final List<float[]> vectors;
    private final EmbeddingClient embeddingClient;

    public record Document(String id, String title, String content) {}
    public record SearchHit(Document doc, double score) {}

    // 建库：文档全部向量化
    public void index(List<Document> documents) {
        this.docs = documents;
        this.vectors = embeddingClient.embedBatch(
            documents.stream().map(d -> d.title() + "\n" + d.content()).toList()
        );
    }

    // 检索：查询向量化 → 与所有文档算相似度 → 取 Top-K
    public List<SearchHit> search(String query, int topK) {
        float[] queryVec = embeddingClient.embed(query);

        return IntStream.range(0, docs.size())
            .mapToObj(i -> new SearchHit(docs.get(i), cosineSimilarity(queryVec, vectors.get(i))))
            .sorted(Comparator.comparingDouble(SearchHit::score).reversed())
            .limit(topK)
            .toList();
    }

    // 余弦相似度：两个向量的夹角余弦值，越大越相似
    static double cosineSimilarity(float[] a, float[] b) {
        double dot = 0, normA = 0, normB = 0;
        for (int i = 0; i < a.length; i++) {
            dot += a[i] * b[i];
            normA += a[i] * a[i];
            normB += b[i] * b[i];
        }
        return dot / (Math.sqrt(normA) * Math.sqrt(normB) + 1e-10);
    }
}
```

#### 常见面试题

> **Q：为什么 RAG 要用向量检索，而不是用 SQL `LIKE` 或 Elasticsearch 全文检索？两者各有什么局限，如何结合？**

**参考答案**：

**核心区别：关键词匹配 vs 语义匹配。**

| 维度 | 关键词检索（SQL LIKE / ES） | 向量检索 |
|------|---------------------------|---------|
| 匹配原理 | 字面匹配（分词后命中） | 语义匹配（向量距离） |
| "退货" vs "退款" | 不命中（词不同） | 命中（语义近） |
| 精确术语/代码名 | **强项**（如 `ERR_CONN_REFUSED`） | 弱项（专有名词语义信息少） |
| 数字/日期范围过滤 | **强项**（`WHERE date > ?`） | 不支持（需混合检索） |
| 可解释性 | 高（命中了哪个词） | 低（只有相似度分数） |
| 索引成本 | 低（倒排索引成熟） | 高（向量存储+ANN 索引） |

**各自的局限**：
- 关键词检索的局限是"词汇鸿沟"（Vocabulary Gap）——用户用语和文档用词不一致就搜不到。中文场景尤其严重（"社保"/"社会保险"/"五险"）。
- 向量检索的局限：(1) 专有名词、编号、精确值检索弱——"查统一社会信用代码 91370102MA3xxxxx 的企业"向量检索几乎无用；(2) 对"否定语义"敏感（"支持退款"和"不支持退款"向量距离很近，语义却相反）。

**结合方案（混合检索，Day 6 详讲）**：两路检索并行——关键词检索（BM25）召回精确匹配，向量检索召回语义匹配，结果用 RRF（Reciprocal Rank Fusion）融合排序。生产级 RAG 的标配。

---

### 知识点 2：向量检索的"数据库原理" — 相似度、Top-K 与 ANN 索引

#### 概念解释

**通俗解释**：有了向量，怎么快速找出"最相近的 K 个"？最朴素的做法是和库里每个向量都算一遍相似度——你的政务库里有 500 万企业，每次查询算 500 万次，太慢。**ANN 索引**就是向量世界的"B+ 树"：牺牲一点点精度（可能漏掉个别真正最近邻），换取几个数量级的速度提升。理解这一点，你就理解了向量数据库的核心。

**专业定义**：

**相似度度量**（决定"近"的定义）：
- **余弦相似度（Cosine Similarity）**：向量夹角，忽略长度只看方向。文本 Embedding 最常用（OpenAI 等模型已归一化，此时余弦=点积）。
- **欧氏距离（L2）**：空间直线距离。图像 Embedding 常用。
- **点积（Inner Product）**：未归一化向量需要，隐含了"模长即重要性"的假设。

**ANN（Approximate Nearest Neighbor，近似最近邻）索引**——两大主流结构：

1. **HNSW（分层可导航小世界图）**：
   - 把向量组织成多层图——上层稀疏（高速公路），下层稠密（城市道路）
   - 查询从顶层入口贪心下降，每层找"更近的邻居"，到底层输出结果
   - **类比**：跳表（Skip List）的空间版——你的 `ConcurrentSkipListMap` 就是这个思想。查询 O(log N)，内存开销大（每向量存图连接）
   - 关键参数：`ef_search`（搜索时候选队列长度）——越大越准越慢

2. **IVF（倒排文件索引）**：
   - 先聚类（如 K-Means 分 1024 个簇），查询时只扫描最近的几个簇
   - **类比**：分区表（Partition Table）——查询只扫相关分区。内存小，但精度依赖聚类质量
   - 关键参数：`nprobe`（扫描几个簇）——越大越准越慢

**精度与速度的权衡公式**：`召回率 ↑ = 扫描候选 ↑ = 延迟 ↑`。HNSW 的 ef_search 从 16 调到 128，召回率可能从 85% 涨到 98%，延迟翻几倍。**没有免费的午餐，只有可调的滑杆**——和数据库的 everything-in-memory vs disk trade-off 一个道理。

#### Java 工程中的应用场景

1. **向量索引选型**：百万级以下数据用内存暴力检索也够（延迟 < 100ms）；千万级以上必须 ANN。政府项目数据量 500 万企业 + 1000 万文档，HNSW 是稳妥选择。
2. **过滤检索（Filtered Search）**：政务场景常见"在某区注册的、行业为软件的企业中做语义搜索"——先 SQL 过滤再向量检索，或用向量数据库的标量过滤功能（Milvus 的 scalar filter）。

```java
// HNSW 参数调优的工程经验（以 Milvus Java SDK 风格为例）
public class VectorIndexConfig {

    // 场景1：知识库检索（准确性优先，可接受 50ms 延迟）
    public IndexParams knowledgeBase() {
        return IndexParams.builder()
            .indexType(HNSW)
            .metricType(COSINE)
            .m(16)              // 每向量图连接数：16-48，越大内存越多、构图越慢、查询越准
            .efConstruction(200) // 建图时候选队列：影响索引质量，200 够用
            .build();
        // 查询时：searchParams.ef_search(64)  // 权衡点在查询参数上
    }

    // 场景2：实时推荐（速度优先，50ms 硬上限）
    public IndexParams realtimeRecommend() {
        return IndexParams.builder()
            .indexType(HNSW)
            .metricType(IP)          // 向量已归一化时 IP = COSINE 但计算更快
            .m(8)                    // 更小的图：省内存、快但略降精度
            .build();
        // 查询时：searchParams.ef_search(16)
    }
}

// 混合检索中的标量过滤（先过滤后向量检索）
public class FilteredVectorSearch {
    // 政务场景："历下区的软件企业中，语义最像'人工智能政策'的 10 家"
    public List<SearchHit> search(String query, Filter filter) {
        var searchRequest = SearchRequest.builder()
            .collection("enterprises")
            .vector(embeddingClient.embed(query))
            .topK(10)
            .filter("district == '历下区' AND industry == '软件和信息技术服务业'")  // 标量过滤
            .build();
        return vectorDb.search(searchRequest);
    }
}
```

#### 常见面试题

> **Q：HNSW 索引的 ef_search 参数从 16 调到 128，召回率从 85% 升到 98%，但延迟从 8ms 涨到 35ms。你的 RAG 系统应该怎么设置？什么情况下宁低勿高？**

**参考答案**：

**先明确：没有全局最优值，只有场景最优值。设置流程是"业务指标 → 检索指标 → 参数"的倒推。**

**第一步：明确召回率对端到端效果的影响有多大。**
RAG 的检索结果要送进 LLM 生成答案。如果 Top-5 检索里混入 1 个不太相关的（召回率 85% 的典型表现），LLM 有一定概率能自己忽略它；但如果**漏掉了唯一正确的文档**（recall@5 不够），LLM 只能瞎编——这是幻觉的直接来源。所以对"答案只存在于少数文档"的任务（政策问答、合规查询），**召回率宁高勿低**。

**第二步：看延迟预算。**
- RAG 链路总延迟 = 检索 + LLM 生成 ≈ 检索 + 1~5 秒
- 检索从 8ms 涨到 35ms，在总延迟里几乎可以忽略（<5%）
- **结论：RAG 场景 ef_search 可以放心调大**——35ms 相比 LLM 的秒级延迟，"贵"得不明显

**什么时候宁低勿高：**
1. **实时推荐/路由场景**：延迟预算 50ms 硬上限，且召回率 85% 对排序结果影响不大（推荐本来就是概率性的）
2. **高 QPS 场景**：检索是主要算力消耗，35ms vs 8ms 意味着 4 倍的索引查询成本，QPS 上不去
3. **有 Rerank 兜底时**：粗召回低一点没关系，反正后面有精排（Day 5 详讲 Rerank——先 ANN 粗筛 Top-50，再精排取 Top-5）

**工程落地建议**：用评测集测 recall@k 与端到端答案质量的关系，找到"召回率再涨、答案质量不再涨"的拐点，设在拐点右侧一点点。

---

### 知识点 3：向量数据库选型与 Java 工程集成

#### 概念解释

**通俗解释**：存向量、查向量需要专门的数据库。选型逻辑和你选 MySQL/OceanBase/Redis 一样——看数据量、看查询模式、看运维成本、看团队熟悉度。好消息是：**你可能根本不用引入新组件**——Elasticsearch 8.x、PostgreSQL (pgvector)、Redis Stack 都支持向量检索，复用现有设施往往是最优解。

**专业定义**：向量数据库选型对比（2026 年 Java 技术栈视角）：

| 方案 | 类型 | 优势 | 劣势 | 适用场景 |
|------|------|------|------|---------|
| **pgvector** | PG 插件 | 事务 + SQL join + 向量一体；运维熟悉 | 性能中等，亿级以上吃力 | 中小规模（<千万）、数据要和业务表关联 |
| **Elasticsearch** | 搜索引擎 | **已有 ES 团队零学习成本**；倒排+向量混合检索天然支持 | 向量检索性能不如专业 DB；内存要求高 | 已有 ES 基础设施、需要混合检索 |
| **Milvus** | 专业向量 DB | 性能强、规模大、生态全 | 新组件运维成本；依赖 etcd/MinIO | 亿级向量、专业向量场景 |
| **Qdrant** | 专业向量 DB | Rust 编写性能好、部署简单（单二进制） | 生态较新 | 中大规模、想要轻量专业方案 |
| **Redis Stack** | 内存 DB | 快、已有 Redis 运维经验 | 容量受内存限制、持久化顾虑 | 缓存型向量、百万级以内 |
| **OceanBase 4.x** | 分布式 SQL | **你已在用**！4.3+ 支持向量能力 | 向量生态较新 | 政务云内闭环、不想加新组件 |

**选型决策树（Java 团队版）**：

```
数据量 < 100 万 且已有 PostgreSQL？
  → pgvector（SQL join 业务数据，爽）

已有 Elasticsearch 团队且需要混合检索（关键词+语义）？
  → ES 8.x dense_vector + KNN（运维零新增）

数据量 > 千万 或 QPS > 500？
  → Milvus 或 Qdrant（专业的事交给专业的 DB）

政务内网/合规要求高，组件要审批？
  → 优先复用现有设施（OceanBase 向量能力 / ES）
```

#### Java 工程中的应用场景

结合你的实际环境（OceanBase + MySQL + Redis + 可能的 ES）：

```java
// 方案A：Spring AI + pgvector（Java 生态最顺滑的 RAG 起步方案）
// 依赖: spring-ai-pgvector-store
@Configuration
public class VectorStoreConfig {

    @Bean
    public VectorStore vectorStore(JdbcTemplate jdbcTemplate, EmbeddingClient embeddingClient) {
        return PgVectorStore.builder(jdbcTemplate, embeddingClient)
            .dimensions(1024)
            .vectorTableName "agent_kb_vectors"
            .initializeSchema(true)
            .build();
    }
}

// 写入：文档 → 切块 → 向量化 → 入库
@Service
public class KnowledgeBaseService {
    private final VectorStore vectorStore;

    public void ingest(List<Document> docs) {
        // Document 是 Spring AI 的抽象，内部自动完成 embed
        vectorStore.add(docs);
    }

    // 检索：一步到位
    public List<Document> search(String query, int topK) {
        return vectorStore.similaritySearch(
            SearchRequest.builder()
                .query(query)
                .topK(topK)
                .similarityThreshold(0.7)   // 相似度阈值，过滤不相关结果
                .build()
        );
    }
}

// 方案B：直接调 Embedding API + 手写内存检索（零依赖，学习原理用）
// 见知识点 1 的 InMemorySemanticSearch —— 建议练习先用这个理解原理
```

#### 常见面试题

> **Q：你们团队已有 MySQL（业务库）、Redis（缓存）、Elasticsearch（日志和搜索）。现在要给政务知识库加 RAG 能力，向量数据怎么存？请给出选型分析和最终建议。**

**参考答案**：

**先问三个问题再选型（避免拿锤子找钉子）：**

1. **数据规模多大？** 政务知识库文档通常 1 万~50 万 chunk（切块后的段落），每个 1024 维 float32 向量约 4KB → 50 万 chunk ≈ 2GB 向量数据。**这个量级任何方案都轻松扛住**——规模焦虑是选型时最常见的过度设计。
2. **检索模式是什么？** 纯语义检索，还是"关键词+语义"混合？政务用户常搜政策文号、文件名（精确）也常问口语化问题（语义）→ 大概率需要混合检索。
3. **运维约束是什么？** 政务内网新增组件要走审批，团队 Java 背景，没人懂 Milvus 运维。

**方案对比分析：**

| 方案 | 分析 |
|------|------|
| 新上 Milvus | 性能过剩（50 万数据用不上），引入 etcd+MinIO 三个新组件，运维成本 > 收益。**否决** |
| Redis Stack | 向量放内存，2GB 可接受，团队会 Redis。但持久化策略要重新设计，且 Redis 向量检索生态较简单。**备选** |
| Elasticsearch | 团队已有、天然支持混合检索（BM25 + KNN 在一次查询里完成）、8.x 的 HNSW 性能够用。**最有竞争力** |
| pgvector | 若有 PG 则顺滑，但该团队是 MySQL——为向量新上 PG 也是新增组件。**否决** |

**最终建议：Elasticsearch 8.x。**
- 复用现有设施和运维经验，零新增组件
- `dense_vector` 字段 + `knn` 查询 + 原有 `match` 查询可组合成混合检索，一次查询双路召回
- 2GB 向量在 ES 内存规划内

**必须说出的 trade-off（面试加分点）**：
- ES 向量检索的 QPS 上限低于专业向量库（数据量涨到千万级、或并发上来后要重新评估 Milvus/Qdrant）
- ES 的 HNSW 参数调优空间小于专业 DB
- 给出**演进路径**：当前 ES 起步 → 数据量或流量超阈值 → 平滑迁移专业向量库（向量数据从源头 Embedding 流水线重新灌即可，不是一次性绑架）

---

## 三、动手练习（20-40 分钟）

### 练习目标：亲手实现语义检索，理解"从文本到向量到 Top-K"的完整链路

**任务 1（15 分钟）：实现余弦相似度 + 内存语义搜索**

不调任何 API，用模拟向量理解数学本质：

```java
public class CosineSimilarityExercise {

    // TODO 1: 实现 cosineSimilarity(float[] a, float[] b)
    // 要求：处理零向量（返回 0），向量长度不一致抛 IllegalArgumentException

    // TODO 2: 用这些"伪向量"验证你的直觉
    // a = [1, 0, 0], b = [0, 1, 0]     → 期望相似度 0（正交，无关）
    // a = [1, 2, 3], b = [2, 4, 6]     → 期望相似度 1（同方向）
    // a = [1, 0],   b = [-1, 0]        → 期望相似度 -1（相反）
    // 验证：夹角越小越相似，与向量长度无关

    // TODO 3: 给定 5 个"文档向量"和 1 个查询向量，实现 topK(2)
    // 思考：如果先归一化再点积，结果和余弦相似度什么关系？
}
```

**任务 2（15 分钟）：调用真实 Embedding API 建一个迷你知识库**

准备 10 段文本（比如 10 条不同的政务办事指南，每条 2-3 句），然后：

```java
public class MiniSemanticSearch {
    // TODO: 基于任务 1 的代码，接入 EmbeddingClient（Day 4 知识点 1 的实现）
    // 1. 把 10 段文本批量向量化（注意用 embedBatch）
    // 2. 用 3 个不同问法检索同一个知识点，观察命中：
    //    - "怎么办营业执照" 
    //    - "开公司需要什么手续"
    //    - "个体户注册流程"
    //    三种问法应该命中同一条指南（如果没命中，思考为什么）
    // 3. 再用 1 个无关查询（"今天天气如何"），确认它排在最后
}
```

**任务 3（10 分钟）：观察"词汇鸿沟"的消失**

```java
// TODO: 对比实验——证明向量检索解决了关键词检索的盲区
// 1. 准备文本对：
//    A: "企业注销登记的办理流程说明"（文档）
//    B1: "公司不想干了怎么取消"（语义同、字面异）
//    B2: "登记"（字面同、信息少）
// 2. 分别计算 embed(A)·embed(B1) 和 embed(A)·embed(B2) 的余弦相似度
// 3. 记录结果，验证：sim(A, B1) 明显高于 sim(A, B2)
//    —— 这就是 SQL LIKE 搜不到 B1 而 RAG 能搜到的原因
```

#### 练习验收标准

- [ ] 余弦相似度三个边界用例（正交/同向/反向）全部通过
- [ ] 三种问法能命中同一条知识（语义检索的核心价值验证）
- [ ] 理解"归一化后点积 = 余弦相似度"（这是性能优化常识）
- [ ] 能用自己的话说出"词汇鸿沟"和向量检索为什么能跨越它

---

## 四、小测验（3 题）

### 题目 1

你的知识库里有文档"小微企业增值税减免政策说明"。用户查询"小规模纳税人有什么税收优惠"，向量检索能命中该文档，但 SQL `LIKE '%税收优惠%'` 检索不到。这体现了向量检索的什么特性？同时，以下哪个查询向量检索反而**不如**关键词检索？

A. 体现了跨语言检索能力；"查询山东省2026年3月发布的政策文件"不如关键词检索
B. 体现了语义泛化能力（不同表述、相近含义）；"统一社会信用代码 91370102MA3XXXXXX 对应的企业"不如关键词检索
C. 体现了模糊匹配能力；"小微企业扶持政策"不如关键词检索
D. 体现了多轮对话理解能力；"增值税税率是多少"不如关键词检索

### 题目 2

你用 Embedding 模型 M1 生成了知识库全部 10 万条向量。三个月后，官方发布了更强的 M2 模型，你想升级。以下哪种做法是正确的？

A. 新查询用 M2 向量化，旧库向量保持 M1——反正都是向量，直接比距离
B. 用 M2 重新向量化全部 10 万条文档，查询也用 M2，全量切换
C. 只把新入库的文档用 M2 向量化，旧文档不动，省成本
D. 两个模型的向量都存，查询时各检索一半结果合并

### 题目 3

生产环境的 RAG 系统反馈"经常漏掉正确答案，LLM 开始编造"。你检查发现检索环节 recall@5 = 62%。以下哪个优化方向**最应该先做**？

A. 换更大的 LLM（如 GPT-4 → GPT-4-Turbo），增强生成能力
B. 提高 ef_search / nprobe 等 ANN 检索参数，加大候选扫描量，先解决召回率问题
C. 给 Prompt 加"如果检索结果不含答案请直接说不知道"，抑制幻觉
D. 把 Top-K 从 5 调到 20，把更多文档塞进上下文

---

## 五、学习策略说明

请回答以上 3 道小测题（可以直接回复选项 + 简要理由）。

- **3 题全对**：向量检索基础扎实，下次进入 Day 5（Chunking 策略与 Rerank 重排序——RAG 效果的两大命门）
- **答对 2 题**：下次开头针对性复习向量检索概念
- **答对 1 题或更少**：下次用更多代码实验重新讲解 Embedding 与检索

---

## 六、学习进度记录

```
【学习进度记录】
当前天数：Day 4 / 25
今日日期：2026-08-31
学习主题：RAG Day 1 — Embedding 与向量检索基础
掌握状态：待评估（取决于小测成绩）

已学知识点：
- [x] Day 1: LLM 基础 / Agent 核心概念 / Prompt Engineering
- [x] Day 2: Token 工程含义 / API 调用原理 / 采样参数调优
- [x] Day 3: Agent 架构全景 / 核心组件设计（ToolRegistry）/ 状态管理与终止条件
- [x] Day 4: Embedding 原理（语义指纹 / 维度即语义坐标 / 同模型才可比 / 词汇鸿沟）
- [x] Day 4: 向量检索原理（余弦相似度 / HNSW≈跳表空间版 / IVF≈分区表 / ef_search 权衡）
- [x] Day 4: 向量数据库选型（pgvector / ES 8.x / Milvus / Qdrant / 决策树 / 混合检索伏笔）

薄弱点记录：
- Day 2: 重试治标不治本（队列限流/缓存/降级才治本）
- Day 2: Agent 推理 temperature 0~0.3；temperature 与 top_p 不能矛盾
- Day 3 小测未作答（已按意愿推进，知识点以速查卡形式复现）

待学路线：
- [ ] Day 5: Chunking 策略与 Rerank 重排序
- [ ] Day 6: 混合检索 + RAG 完整管道 Java 实现
- [ ] Day 7: RAG 进阶（Lost in the Middle / 自查询 / 纠错）
- [ ] Day 8-10: 工具调用与 MCP 协议
- [ ] Day 11-13: 记忆系统设计
- [ ] Day 14-16: 规划（ReAct / Plan-and-Execute / Reflexion）
- [ ] Day 17-19: 工作流编排
- [ ] Day 20-22: 多 Agent 协作
- [ ] Day 23-25: 评估与生产部署

间隔复习提醒：
- Day 5 将复习：Embedding 三特性（同模型可比 / 不可逆 / 维度由模型定）
- Day 6 将复习：HNSW ef_search 权衡 + 向量 DB 选型决策树
- Day 7 将复习：Agent 四道终止保险（Day 3）

下次对话请粘贴以上进度记录，我会据此继续教学。
```

---

> **提示**：请回答 3 道小测题后，将「学习进度记录」内容保存。下次学习时粘贴该记录，我就能从正确位置继续。
