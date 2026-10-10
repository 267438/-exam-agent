# Java 基础学习 — 第 7 天

> 每日约 60 分钟 | 主题：异常 | 改写自 JavaGuide 2.1.5

---

## 今日知识点

---

### 知识点 1：Throwable、Exception、Error

#### 概念解释

所有可抛出的东西都是 `Throwable`。两条主干：

- **Exception**：程序应当处理或声明的异常。其中 `RuntimeException` 及其子类是**非受检**的（Unchecked），编译器不强制处理；其余 Exception 是**受检**的（Checked），必须 `catch` 或 `throws`。
- **Error**：严重的运行时问题（如 `OutOfMemoryError`、`StackOverflowError`）。**不建议 catch**。线程往往无法正常继续；不等于整个 JVM 立刻死亡，但当普通业务分支处理是错的。

`ClassNotFoundException` 是 Exception：动态加载找不到类，可预期、可捕获。`NoClassDefFoundError` 是 Error：类初始化失败后再用、或缺 jar，通常表示环境/类加载已经坏了。

**关键术语**：受检 = 编译器强制面对；非受检 = 多半是 bug 或不可恢复环境问题（含 Error）。

#### Java 工程中的应用场景

1. **API 边界**：入参非法抛 `IllegalArgumentException`（非受检），不要为了「看起来专业」定义一堆无意义的 checked 异常。
2. **调用 JDBC/IO**：受检异常必须处理；常见做法是在基础设施层转换成业务非受检异常，避免每个 Service 方法签名都 `throws SQLException`。
3. **监控**：Error 应让进程崩溃或被编排重启，而不是吞掉后返回 HTTP 200。

#### 常见面试题

> **Q：Checked 和 Unchecked 怎么分？你更倾向用哪个？**

**参考答案：** 除 `RuntimeException` 外的 `Exception` 是 checked；`RuntimeException` 与 `Error` 是 unchecked。现代业务代码默认非受检，把 bug 暴露出来修。只有「调用方必须做业务选择」（如余额不足要引导充值）才用 checked——且要真的有处理分支，而不是一律 `e.printStackTrace()`。

---

### 知识点 2：try / catch / finally 的真实顺序

#### 概念解释

`try` 包可能失败的代码。`catch` 按类型匹配，应先捕捉更具体的子类。`finally` 在 `try`/`catch` 之后、方法返回之前执行——**包括 try 里已经 return**。

**不要在 finally 里 return**：它会吞掉 try 里准备返回的值，也吞掉 try 里抛出的异常。`System.exit`、`halt`、杀进程、掉电时 finally 不会跑；未捕获异常导致线程结束前，语言规则仍会跑 finally。

```java
static int demo(int v) {
    try {
        return v * v;
    } finally {
        if (v == 2) {
            return 0; // 永远不要这样写
        }
    }
}
// demo(2) == 0，try 的 4 被丢弃
```

#### Java 工程中的应用场景

1. **释放锁/连接**：用 finally 或下一节的 try-with-resources，不要指望调用方记得 close。
2. **日志**：catch 后要记录并决定上抛还是转译，空 catch 是线上事故温床。
3. **多 catch**：Java 7+ 可用 `catch (A | B e)`，注意 `e` 是 final 的交集类型。

#### 常见面试题

> **Q：finally 一定会执行吗？try 和 finally 都 return 谁赢？**

**参考答案：** 不是一定。JVM 被 `exit`/`halt`、进程被杀时不会执行。都 return 时，finally 的 return 覆盖 try 的返回值——所以禁止在 finally 里 return。

---

### 知识点 3：try-with-resources 才是关资源的默认写法

#### 概念解释

实现了 `AutoCloseable`（`Closeable` 是其子接口）的对象，可在 `try (...)` 里声明。try 体结束（正常或异常）后，**先关资源，再执行 catch/finally**。多个资源按声明的**逆序**关闭。关闭时抛出的异常会作为 suppressed 挂在主异常上，用 `getSuppressed()` 能看到——这比 try-finally 里 close 覆盖主异常更可诊断。

```java
try (var in = Files.newInputStream(path);
     var out = Files.newOutputStream(dest)) {
    in.transferTo(out);
}
```

《Effective Java》立场：必须关闭的资源，优先 try-with-resources，不要手写 finally close。

#### Java 工程中的应用场景

1. **文件、Socket、JDBC Statement**：全部走 TWR。
2. **自己的资源**：实现 `AutoCloseable`，`close` 做成幂等。
3. **Java 9+**：try 括号里可以使用「 effectively final」的已有变量，不必重新声明。

#### 常见面试题

> **Q：try-with-resources 里 catch/finally 和 close 谁先执行？为什么它比 try-finally 更不容易丢异常？**

**参考答案：** 先 close 再 catch/finally。TWR 把 close 抛出的异常挂到主异常的 suppressed 上；手写 finally 若 close 再抛，常把 try 里的根因盖掉。

---

### 练习目标：把泄漏的 Scanner 改成 TWR

把下面代码改成 try-with-resources，并保证文件不存在时仍能打出受检异常信息（不要 `printStackTrace` 了事，转成带上下文的 unchecked 或返回错误对象均可，但必须关掉资源）：

```java
Scanner scanner = null;
try {
    scanner = new Scanner(new File("input.txt"));
    while (scanner.hasNextLine()) {
        System.out.println(scanner.nextLine());
    }
} catch (FileNotFoundException e) {
    e.printStackTrace();
} finally {
    if (scanner != null) {
        scanner.close();
    }
}
```

#### 练习验收标准

- [ ] 没有手写 `close()`
- [ ] `FileNotFoundException` 有明确处理或转译
- [ ] finally 里没有 `return`

---

## 小测验

---

### 题目 1

下列哪项是 Error 而不是 Exception？

A. `ClassNotFoundException`  
B. `SQLException`，数据库访问出错时抛出  
C. `NoClassDefFoundError`  
D. `IllegalArgumentException`

---

### 题目 2

关于 finally，哪项正确？

A. try 中 return 后 finally 仍会执行，别在其中 return  
B. 任何情况下 finally 都会执行，包括 `System.exit(1)`  
C. finally 只在 try 块抛出异常时才会执行，正常返回时不执行  
D. catch 与 finally 只能二选一，写了 finally 就不能再写 catch

---

### 题目 3

为什么处理文件流时优先 try-with-resources？请从「关闭顺序」和「异常是否被覆盖」两点说明。

---

## 学习策略说明

- **3 题全对**：明天讲 static/final，异常里的「谁来持有资源」会用到静态与生命周期。
- **未全对**：留在今天。错题从明天起出现在待办。进入下一天时，讲义开头会列出还没稳住的题。
