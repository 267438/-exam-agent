# Java 基础学习 — 第 11 天

> 每日约 60 分钟 | 主题：反射 | 改写自 JavaGuide 2.1.9，并点到 SPI

---

## 今日知识点

---

### 知识点 1：反射是「运行时打开类的结构」

#### 概念解释

通常调用在编译期就绑定了方法符号。反射让你在**运行时**拿到 `Class`，列出字段/方法/构造器，并在访问控制允许时读写、调用。框架靠它做：扫描注解、装配 Bean、调用 Getter、动态代理。

获取 `Class` 的常见方式：

| 方式 | 会不会初始化类 | 适用 |
|---|---|---|
| `Foo.class` | 不会（仅加载到拿 Class 对象） | 编译期已知类型 |
| `obj.getClass()` | 实例已经存在，类早已初始化 | 你已经有对象 |
| `Class.forName("a.b.Foo")` | 默认会初始化（执行静态块） | 插件名来自配置 |
| 类加载器 `loadClass` | 通常不初始化直到首次主动使用 | 容器自己管加载 |

`getMethods()`：当前类型可见的 **public** 方法（含继承）。`getDeclaredMethods()`：本类**声明**的方法（含 private，不含父类）。调用 private 需要 `setAccessible(true)`，在模块系统（Java 9+）下还可能被 `--illegal-access` / 模块封装拒绝。

```java
Class<?> c = Class.forName("com.example.User");
Object u = c.getConstructor(String.class).newInstance("Ada");
Method m = c.getMethod("name");
Object n = m.invoke(u);
```

#### Java 工程中的应用场景

1. **Spring `@Component`**：启动时扫描类上的注解，这就是反射读 Annotation。
2. **配置驱动插件**：类名写在配置里，`forName` + `newInstance`（现代用 `getDeclaredConstructor().newInstance()`，`Class.newInstance` 已过时）。
3. **测试**：Mockito / 部分测试工具用反射改字段；能不用就不用，优先可测试的设计。

#### 常见面试题

> **Q：反射的优点和代价？业务代码要不要直接用？**

**参考答案：** 优点是灵活，框架能对用户类「开箱即用」。代价：编译期检查被绕过（含泛型）、更慢（元数据查找、无法轻易内联、可能拆箱）、破坏封装、模块后更易失败。业务代码优先普通调用；把反射留在框架/基础设施，并缓存 `Method`/`Field` 句柄。

---

### 知识点 2：调用、异常与性能

#### 概念解释

`Method.invoke` 把受检异常包进 `InvocationTargetException`，真正原因在 `getCause()`。忘记拆包会在日志里只看到一层包装。

性能：第一次查找方法、检查访问权限、拆装箱参数都贵。框架会缓存 `Method`，或改用 `MethodHandle` / 运行时生成的调用字节码（LambdaMetafactory、Lambda 表达式的引导）把后续调用变成接近直接调用。**不要用「反射慢」否定 Spring**——慢在你自己热路径里每次 forName。

泛型擦除后，反射可以往 `List<String>` 里 `add(1)`，编译期网被绕开，这是不安全的。

```java
try {
    method.invoke(target, args);
} catch (InvocationTargetException e) {
    throw e.getCause(); // 或再包成业务异常，不要只 log invoke 本身
}
```

#### Java 工程中的应用场景

1. **RPC / 消息**：按方法名字符串分发时，启动时建 `Map<String, Method>`，运行时不要扫描。
2. **JSON 绑定**：Jackson 读 getter 或字段，有缓存；自己写解析器不要每条记录 getMethod。
3. **安全**：用户输入的类名不要直接 `forName`（反序列化 gadget、任意类加载）。

#### 常见面试题

> **Q：`invoke` 抛的异常为什么常常不是业务方法里抛的那个？**

**参考答案：** 业务异常被包在 `InvocationTargetException` 里。应 `getCause()`。另外 `IllegalAccessException`、`IllegalArgumentException` 是反射机制自己的失败，与业务无关。

---

### 知识点 3：从反射到 SPI（为本课收口做铺垫）

#### 概念解释

**SPI（Service Provider Interface）**：接口在核心包，实现放在可插拔模块里。约定在 `META-INF/services/接口全名` 文件中列出实现类名。`ServiceLoader.load(Foo.class)` 用类加载器读这些名字，再**反射创建**实例。JDBC 驱动、`java.util.ServiceLoader`、部分日志门面都用这套。

它和「自己 `forName`」的差别是：**发现实现**被标准化了，仍建立在反射/类加载上。Day 12 的动态代理则是「在运行时生成实现类」，同样常在 `InvocationHandler.invoke` 里用 `Method`。

基础课只需记住：你会用接口编程，实现从哪来可以是编译期依赖、可以是 SPI、可以是 Spring 扫描——后两者都离不开反射。

```text
META-INF/services/com.example.Codec
com.example.JsonCodec
```

```java
for (Codec c : ServiceLoader.load(Codec.class)) {
    c.encode(obj);
}
```

#### Java 工程中的应用场景

1. **数据库驱动**：`Class.forName("com.mysql.cj.jdbc.Driver")` 在 JDBC 4 之后常常不必写，改由 SPI 发现。
2. **加密、序列化插件**：核心包不依赖具体实现，测试可换 fake。
3. **不要**在 SPI 实现的静态块里做重 I/O；`ServiceLoader` 可能在预料不到的时候加载。

#### 常见面试题

> **Q：SPI 和普通接口注入（Spring）有何不同？**

**参考答案：** 都是面向接口。SPI 用类路径文件 + `ServiceLoader`（JDK 自带、无容器）；Spring 用组件扫描/显式 Bean 定义，能力更强（作用域、依赖注入）。两者创建实例时都可能用反射。选哪个取决于你有没有 IoC 容器。

---

### 练习目标：用反射调用一个 private 方法，再改成不需要反射

```java
final class Secret {
    private String greet(String name) {
        return "hi " + name;
    }
}
```

1. 用 `getDeclaredMethod` + `setAccessible` + `invoke` 调 `greet`。
2. 若在 JDK 17+ 模块里失败，记录错误信息（封装是特性不是 bug）。
3. 把 `greet` 改成包内可见或抽出接口，用普通调用替换反射。对比哪一种能被编译器检查。

#### 练习验收标准

- [ ] 能拆 `InvocationTargetException`
- [ ] 明白 `setAccessible` 不是永远成功
- [ ] 最终业务代码不再依赖反射

---

## 小测验

---

### 题目 1

`Class.forName("a.b.Foo")` 相较于 `Foo.class` 的典型差别是：

A. 前者一定更快  
B. 前者默认会初始化类（跑静态块），后者取类字面量不会为了这个目的初始化  
C. 前者不需要字符串，更安全  
D. 两者在任何 JVM 上都完全等价

---

### 题目 2

`getDeclaredMethods()` 返回的是：

A. 本类声明的方法（含 private），不含父类方法  
B. 所有 public 方法含继承  
C. 仅 static 方法  
D. 仅构造器

---

### 题目 3

为什么框架大量使用反射，而业务热路径仍应避免每次请求 `Class.forName`？SPI 在其中扮演什么角色？

---

## 学习策略说明

- **3 题全对**：明天用代理把「拦截调用」说清楚，并收口序列化风险。
- **答对 2 题**：明天先看 `InvocationHandler` 里的 `Method.invoke`。
- **答对 1 题或更少**：明天从 `Foo.class` vs `forName` 再对照静态块是否执行。
