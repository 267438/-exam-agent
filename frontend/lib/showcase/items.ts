/**
 * 大屏展示页 `/showcase` 的静态题库（docs/specs/2026-09-23-showcase-design.md §6）。
 *
 * 内容全部摘自公开课原文（`docs/public-courses/<slug>/day-NN.md` 与
 * `docs/ai-learning/ai-learning-dayNN.md` 的「概念解释」），为 84px 大屏字号手写改写。
 * 改课程原文时必须同步复核本文件——`scripts/test-showcase-items.mjs`
 * 会校验 `sourceHeading` 在原文里还在。
 *
 * ★ `agent-learning` 只允许 Day 1–4：Day 5 起是用户按需生成的**私有**内容，
 *   不得出现在公共屏幕上。
 */

export type ShowcaseItem = {
  courseSlug: "java-basics" | "agent-learning";
  day: number;
  /** 原文三级标题（去掉「知识点 N：」前缀），校验脚本据此对照原文 */
  sourceHeading: string;
  /** 大屏题面，问句，≤ 24 字 */
  prompt: string;
  /** 揭晓讲解，≤ 90 字，只写原文「概念解释」里已有的结论 */
  reveal: string;
  /** 同一天其余知识点的短名，≤ 2 个，用于「第 N 天还会讲」 */
  alsoToday: string[];
};

export const SHOWCASE_ITEMS: ShowcaseItem[] = [
  /* ---------------- Java 基础（12 天） ---------------- */
  {
    courseSlug: "java-basics",
    day: 1,
    sourceHeading: "JDK、JRE 与 JVM 分别干什么",
    prompt: "只跑别人的 Java 程序，用装 JDK 吗？",
    reveal:
      "不一定。跑编译好的程序，有能执行字节码的运行时就够；现代发行版以 JDK 为主，再用 jlink 裁出定制运行时。",
    alsoToday: ["字节码与 JIT", "方法区与直接内存"],
  },
  {
    courseSlug: "java-basics",
    day: 2,
    sourceHeading: "包装类与缓存区间",
    prompt: "包装类用 == 比数值，靠得住吗？",
    reveal:
      "自动装箱走 valueOf，-128 到 127 返回缓存里的同一个对象，所以 100 == 100 常为 true，200 就不一定了。比数值请用 equals。",
    alsoToday: ["八种基本类型", "装箱拆箱的 NPE"],
  },
  {
    courseSlug: "java-basics",
    day: 3,
    sourceHeading: "Java 只有值传递",
    prompt: "方法能换掉调用方手里的对象吗？",
    reveal:
      "不能。Java 只有值传递：实参求值后，拷贝一份交给形参。传对象时拷贝的是引用的值，对形参重新赋值只改这份拷贝，调用方的引用不动。",
    alsoToday: ["形参共享同一对象", "三类经典题"],
  },
  {
    courseSlug: "java-basics",
    day: 4,
    sourceHeading: "重载与重写",
    prompt: "只改返回类型，算重载吗？",
    reveal:
      "不算。重载看方法名加参数列表，返回类型不同不能单独构成重载，编译期按静态类型选。重写是子类给出同签名实现，运行期按对象实际类型动态分派。",
    alsoToday: ["抽象类与接口", "封装继承多态"],
  },
  {
    courseSlug: "java-basics",
    day: 5,
    sourceHeading: "`==` 与 `equals` 比的不是同一件事",
    prompt: "没重写 equals，两个「相等」的对象相等吗？",
    reveal:
      "不相等。Object 的默认 equals 就是 ==，比的是两个引用是否指向同一对象。包装类、String、List 都重写过，比的是内容；自己写的实体类不重写，比的还是引用。",
    alsoToday: ["hashCode 契约", "写好一份 equals"],
  },
  {
    courseSlug: "java-basics",
    day: 6,
    sourceHeading: "String 为什么不可变",
    prompt: "String 为什么不可变？",
    reveal:
      "字符数组是私有的，也没有任何方法能改它；类又是 final，子类没法打破这个约定。final 只挡住换数组，挡不住改内容——不可变靠的是「不暴露、不修改」的契约。",
    alsoToday: ["常量池与 intern", "StringBuilder"],
  },
  {
    courseSlug: "java-basics",
    day: 7,
    sourceHeading: "try / catch / finally 的真实顺序",
    prompt: "在 finally 里 return，会怎样？",
    reveal:
      "它会吞掉 try 里准备返回的值，也吞掉 try 里抛出的异常。finally 在方法真正返回之前执行——包括 try 里已经写了 return 的情况。",
    alsoToday: ["Throwable 两主干", "try-with-resources"],
  },
  {
    courseSlug: "java-basics",
    day: 8,
    sourceHeading: "final 的三层含义",
    prompt: "final 修饰的 List，还能 add 吗？",
    reveal:
      "能。final 修饰引用只是不能改指向，对象内容仍可变，final List 照常 add。final 类不能被继承，final 方法不能被重写，final 变量只能赋值一次。",
    alsoToday: ["static 属于类型", "this 与 super"],
  },
  {
    courseSlug: "java-basics",
    day: 9,
    sourceHeading: "类型擦除与桥方法",
    prompt: "运行时的 List，还记得元素类型吗？",
    reveal:
      "不记得。泛型主要是编译期机制：编译后类型参数被擦除，List<String> 和 List<Integer> 在运行时是同一个 List，所以不能 new T()。",
    alsoToday: ["编译期类型安全", "通配符与 PECS"],
  },
  {
    courseSlug: "java-basics",
    day: 10,
    sourceHeading: "BigDecimal 的正确用法",
    prompt: "比金额，能用 equals 吗？",
    reveal:
      "别用。equals 同时比较数值和 scale，1 和 1.0 判为 false；比「钱相不相等」要用 compareTo == 0。除法必须给舍入模式，否则除不尽时抛异常。",
    alsoToday: ["浮点为何不准", "金额怎么存"],
  },
  {
    courseSlug: "java-basics",
    day: 11,
    sourceHeading: "调用、异常与性能",
    prompt: "反射真的很慢，Spring 怎么还敢用？",
    reveal:
      "慢的是每次查找方法、检查访问权限、拆装箱参数。框架把 Method 缓存起来，或用 MethodHandle 与运行时生成的调用字节码，把后续调用做得接近直接调用。",
    alsoToday: ["运行时打开类结构", "从反射到 SPI"],
  },
  {
    courseSlug: "java-basics",
    day: 12,
    sourceHeading: "代理要解决的是「不改原类，却能在调用前后加代码」",
    prompt: "不改原类，怎么给方法加日志和事务？",
    reveal:
      "用代理。代理对象实现与目标相同的接口，把调用转给真正的对象，并在前后插入日志、事务、权限、重试。Spring AOP 对接口默认走 JDK 动态代理。",
    alsoToday: ["序列化与默认选择", "12 天收成一张图"],
  },

  /* ---------------- 大模型 Agent（仅 Day 1–4） ---------------- */
  {
    courseSlug: "agent-learning",
    day: 1,
    sourceHeading: "大语言模型（LLM）基础概念",
    prompt: "大模型是在搜索答案吗？",
    reveal:
      "不是。它读完海量文字后，学的是「接下来最可能说什么」——给一段话，生成最合理的续写。一个汉字约占一到两个 Token，上下文窗口是它一次能看到的最大长度。",
    alsoToday: ["什么是 AI Agent", "Prompt 基础"],
  },
  {
    courseSlug: "agent-learning",
    day: 1,
    sourceHeading: "什么是 AI Agent",
    prompt: "大模型为什么查不了明天的天气？",
    reveal:
      "它只能根据训练时读过的文字续写。Agent 给它配上工具：自己决定查什么、怎么查，看到结果再接着想，循环到任务完成——相当于给聪明实习生配上电脑和软件账号。",
    alsoToday: ["LLM 基础", "Prompt 基础"],
  },
  {
    courseSlug: "agent-learning",
    day: 2,
    sourceHeading: "Token 与上下文窗口的工程含义",
    prompt: "Prompt 超长，模型报什么错？",
    reveal:
      "输入加输出超过上下文窗口，有的模型直接报错拒绝，有的截断最早的内容。Token 还是计价单位：输入输出分别计费，输出通常贵三到四倍。",
    alsoToday: ["API 调用原理", "采样参数调优"],
  },
  {
    courseSlug: "agent-learning",
    day: 3,
    sourceHeading: "Agent 架构全景 — 感知→推理→行动→记忆循环",
    prompt: "Agent 和大模型对话，差在哪一步？",
    reveal:
      "差在自主循环。普通调用是一问一答；Agent 反复看任务、想怎么做、调工具、记结果，再决定下一步，直到完成。四个模块——感知、推理、行动、记忆——构成闭环。",
    alsoToday: ["核心组件设计", "状态与终止条件"],
  },
  {
    courseSlug: "agent-learning",
    day: 4,
    sourceHeading: "Embedding — 文本的\"语义指纹\"",
    prompt: "搜索为什么听不懂人话？",
    reveal:
      "关键词匹配只看字面。Embedding 把一段文本变成一串数字——意思相近，指纹也相近。「怎么退货」和「退款流程」用词不同，向量距离却很近。语义匹配才懂人话。",
    alsoToday: ["相似度与 ANN 索引", "向量库选型"],
  },
];
