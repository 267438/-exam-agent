# Java 基础学习 — 第 12 天

> 每日约 60 分钟 | 主题：代理与序列化（基础课收口） | 改写自 JavaGuide 2.1.8 / 2.1.10

---

## 今日知识点

---

### 知识点 1：代理要解决的是「不改原类，却能在调用前后加代码」

#### 概念解释

代理对象实现与目标相同的接口（或子类），把调用转给真正的对象，并在前后插入日志、事务、权限、重试。

- **静态代理**：手写一个 `SmsProxy implements SmsService`，编译期就有 `.class`。接口加方法时，目标和代理都要改。业务里几乎不用，只为理解概念。
- **JDK 动态代理**：运行时生成实现**接口**的类，调用进 `InvocationHandler.invoke(proxy, method, args)`。目标必须有接口。Spring AOP 对接口默认走这条。
- **基于子类的代理**（历史上的 CGLIB、现在的 ByteBuddy 等）：目标无接口时，生成子类覆盖方法。`final` 类/方法无法被覆盖。

```java
SmsService target = new SmsServiceImpl();
SmsService proxy = (SmsService) Proxy.newProxyInstance(
        SmsService.class.getClassLoader(),
        new Class<?>[] {SmsService.class},
        (p, method, args) -> {
            Object r = method.invoke(target, args);
            return r;
        });
```

动态代理内部仍然用到 Day 11 的 `Method.invoke`。

#### Java 工程中的应用场景

1. **事务 / 数据源**：Spring `@Transactional` 本质是代理。自调用 `this.foo()` 不进代理，事务失效——这是基础课就要埋的坑。
2. **RPC 客户端**：看起来像本地接口，实际 handler 里把参数序列化发出去。
3. **不要**给 `final` 类做 CGLIB 代理；优先面向接口，JDK 代理更干净。

#### 常见面试题

> **Q：JDK 动态代理为什么要求接口？静态代理为什么不够？**

**参考答案：** `Proxy.newProxyInstance` 生成的类 implements 你传入的接口列表，并不修改原类。没有接口就无法用这条 API（除非走子类代理）。静态代理每个目标手写一份，接口演化时全改，无法给「运行时才知道的类」做拦截。

---

### 知识点 2：序列化是什么、JDK 自带的为什么不作为默认选择

#### 概念解释

**序列化**：把对象变成可存储/可传输的形式（字节、JSON、XML…）。**反序列化**：再变回对象。用途：缓存、RPC、持久化。普通 Java 对象在 JVM 堆里待着**不需要**序列化。

协议属于应用层的表示问题（对应 OSI 表示层那类职责），不是 TCP 本身。

JDK `Serializable` 标记接口 + `ObjectOutputStream`：

- 必须显式声明 **`serialVersionUID`**。不声明则运行时按类结构计算，字段一改，旧数据 `InvalidClassException`。
- `static` / `transient` 字段默认不进流。UID 本身是 static，但会写入流做版本校验，这是特例，不要用「static 不序列化」去抬杠 UID。
- **安全**：反序列化可触发任意类的 `readObject`，是经典攻击面。不要对不可信字节用 `ObjectInputStream`。
- **性能与跨语言**：JDK 二进制与别的语言不互通，效率一般。工程默认 JSON（Jackson）、Protobuf、Hessian 等。

```java
public final class Ticket implements Serializable {
    @Serial
    private static final long serialVersionUID = 1L;
    private transient String cache;
    private final String id;
}
```

#### Java 工程中的应用场景

1. **Redis / HTTP**：用 JSON 或 Protobuf，不要把 `Serializable` 对象直接当缓存值（除非框架明确）。
2. **RMI / 老会话复制**：可能还在用 JDK 序列化，升级类字段时必须评估 UID。
3. **DTO 演进**：加字段要有默认值策略；删字段要能容忍旧数据。

#### 常见面试题

> **Q：为什么强烈建议手写 serialVersionUID？JDK 序列化适合当 RPC 默认协议吗？**

**参考答案：** 缺省 UID 随类结构变，一次重构就让旧字节失效。JDK 序列化不安全、不快、不跨语言，RPC 应选有 schema 的协议。`Serializable` 只表示「这类可能被 JDK 流处理」，不是「这就是我们的传输格式」。

---

### 知识点 3：把 12 天收成一张可调用的地图

#### 概念解释

本课没有覆盖集合源码、并发、JVM 内存与 GC、NIO、语言新特性。那些是后续公开课。你现在应能把下面这条链说圆：

**类型与值**（Day 2–3）→ **对象契约**（Day 4–6 equals/String）→ **失败与资源**（Day 7）→ **成员修饰**（Day 8）→ **编译期安全**（Day 9）→ **钱**（Day 10）→ **运行时打开类型**（Day 11–12 反射/代理/序列化）。

判断自己是否「会基础」的标准不是背题，而是：

1. 能指出一段代码是编译期问题还是运行期问题。
2. 能解释为什么 `==`、`equals`、`compareTo` 在包装类 / String / BigDecimal 上表现不同。
3. 知道框架魔法底下大概是反射 + 代理，并且知道自调用会绕过代理。

#### Java 工程中的应用场景

1. **Code Review**：看到 `double` 金额、`equals` 重载成 `equals(User)`、循环 `s +=`、空 catch、`new Integer`，能直接标缺陷。
2. **排障**：事务不生效先查是不是 `this.xxx()`；反序列化异常先查 UID 与不可信输入。
3. **继续学**：下一门优先 Java 集合（HashMap/List 契约正好建立在 Day 5 上）。

#### 常见面试题

> **Q：动态代理和序列化同时出现在 RPC 里时，各自负责什么？**

**参考答案：** 代理让调用方以为在调本地接口；handler 里把参数**序列化**成字节发到远端，把返回值**反序列化**回来。代理解决「拦截/转发」，序列化解决「如何变成字节」。JDK 动态代理不负责跨进程格式。

---

### 练习目标：写一个计时 JDK 代理，并拒绝 JDK 序列化不可信输入

1. 给 `Calculator.add(int,int)` 做 JDK 动态代理，在 `invoke` 前后打印耗时。
2. 写一个方法 `static Object decode(byte[] trusted)`，文档写明「仅接受本进程写出的字节」；对外部输入直接拒绝（抛异常），不要 `ObjectInputStream.readObject`。
3. 列出本课 12 天各用一句话，作为你自己的速查卡（不必提交进仓库）。

#### 练习验收标准

- [ ] 代理必须基于接口
- [ ] 不演示对不可信字节反序列化
- [ ] 能说出 `@Transactional` 自调用失败的原因

---

## 小测验

---

### 题目 1

JDK 动态代理的限制是：

A. 目标类必须是 final  
B. 目标必须暴露接口（生成类去实现这些接口）  
C. 不能在 invoke 里调用目标方法  
D. 只能代理 static 方法

---

### 题目 2

关于 JDK 序列化，哪项最妥当？

A. 所有 DTO 都应 implements Serializable 作为默认传输方式  
B. 应声明 serialVersionUID；不要对不可信字节使用 ObjectInputStream；新系统优先 schema 化协议  
C. static 字段都会被写入流，所以 UID 能工作  
D. 序列化发生在 TCP 传输层

---

### 题目 3

Spring 里一个 `@Transactional` 方法被**同类另一个方法**通过 `this` 调用，事务为什么可能不生效？这和今天的代理模型有何关系？

---

## 学习策略说明

- **3 题全对**：12 天既定内容结束。复习用错题本；集合课是下一门公开课，不在本课按需生成。
- **答对 2 题**：把静态代理手写一遍，再对比动态代理生成的调用栈。
- **答对 1 题或更少**：先跑通 `Proxy.newProxyInstance` 最小例子，再谈序列化风险。

本课 `allow_generated_days=false`：没有 Day 13 按钮。若要加 SPI 专章或 Unsafe，新增 `day-13.md` 后重新 ingest。
