# Java 基础学习 — 第 6 天

> 每日约 60 分钟 | 主题：String | 改写自 JavaGuide 2.1.4，对照 Java SE 21 `String` 文档

---

## 今日知识点

---

### 知识点 1：String 为什么不可变

#### 概念解释

`String` 是 `final` 类，内部用私有数组存字符。Java 9 起这个数组是 `byte[]`（紧凑字符串：Latin-1 一字节/字符，否则 UTF-16），不再是 `char[]`。不可变的真正原因不是「数组被 final 修饰」——`final` 只让引用不能指向别的数组，**数组内容仍可能被改**。`String` 不可变是因为：

1. 存储数组私有，**没有**任何方法能改它（且 `String` 自己也不改）。
2. 类是 `final`，子类不能打破这个约定。
3. 构造时拷贝/共享策略保证外界拿不到可变后门（实现细节随版本变，契约不变）。

不可变带来：可安全入常量池、hash 可缓存、多线程共享不必锁。

```java
String s = "hi";
s.concat("!");  // 返回新 String，s 仍是 "hi"
```

#### Java 工程中的应用场景

1. **当 Map 键、当并发共享配置**：String 天然适合。
2. **密码**：不可变意味着一旦创建，GC 前无法清内存。敏感数据用 `char[]` 并在用完 `Arrays.fill` 清零。
3. **拼接**：循环里 `s = s + next` 每次新对象。改用 `StringBuilder`（见知识点 3）。

#### 常见面试题

> **Q：`private final char[] value`（或 `byte[]`）是不可变的原因吗？**

**参考答案：** 不充分。`final` 挡的是换数组，不挡改元素。不可变靠「不暴露、不修改」的 API 契约，再加上类本身不能被继承来破坏。Java 9+ 存储改为 `byte[]`，理由是省内存，不改变不可变语义。

---

### 知识点 2：常量池、字面量与 `intern`

#### 概念解释

类加载时，字符串字面量和编译期常量会进入 **字符串常量池**（Java 7 起池在堆上）。`String.intern()`：若池中已有「内容 equals 的串」，返回池里那个引用；否则把当前串放入池并返回它。官方契约：`s.intern() == t.intern()` 当且仅当 `s.equals(t)`。

```java
String x = "ab";
String y = "ab";
String z = new String("ab");
String w = new String("ab").intern();
// x == y     true  （字面量同一池对象）
// x == z     false （new 在堆上另建对象，通常仍会用到池里的 "ab" 来初始化）
// x == w     true  （intern 回到池引用）
```

`new String("ab")` 至少保证有一个新的 `String` 实例；字面量 `"ab"` 是否已在池中，决定还是否**额外**用到池对象。面试「创建几个对象」要说清「运行几次、池里事先有没有」。

不要在业务里靠 `intern` 做去重缓存：池是全局的，不受你控制，乱用会增大驻留内存。

#### Java 工程中的应用场景

1. **日志与比较**：内容比较一律 `equals`。只有在解释「为什么两个字面量 == 为 true」时才提池。
2. **`switch (string)`**：编译器生成的是 equals 链/哈希，不要求你 intern。
3. **动态 SQL、JSON 解析**产出的新 String 默认不在池里，`==` 比较必然翻车。

#### 常见面试题

> **Q：`String s = new String("abc");` 创建了几个对象？**

**参考答案：** 运行这句会在堆上 **new 一个 String 实例**。字面量 `"abc"` 若此前未入池，还会在池中有一个。所以常见答法是「一个或两个，取决于池里有没有 `abc`」。不要背死「永远两个」。

---

### 知识点 3：StringBuilder / StringBuffer 与 `+`

#### 概念解释

- **StringBuilder**：可变字符序列，**非线程安全**，单线程拼接首选。
- **StringBuffer**：方法带同步，线程安全，单线程没必要用。现代 JVM 锁消除可能缩小差距，但语义上仍该选对。
- **`+`**：编译器对**编译期能确定**的常量拼接会直接合成一个字面量；对变量拼接，现代编译器（Java 9+ 用 `StringConcatFactory`，更早常用 `StringBuilder`）在**一条表达式**里生成高效拼接。危险的是 **循环里** `s += next`，每轮都可能产生新的中间串。

Java 9+ 的 `AbstractStringBuilder` 同样改为 `byte[]` 存储，与 `String` 对齐。

```java
String join(List<String> parts) {
    StringBuilder sb = new StringBuilder();
    for (String p : parts) {
        sb.append(p);
    }
    return sb.toString();
}
```

#### Java 工程中的应用场景

1. **循环、未知次数拼接**：自己持有 `StringBuilder`，或 `String.join` / `Collectors.joining`。
2. **多线程往同一缓冲写**：才考虑 `StringBuffer` 或外部同步；更常见是每线程一个 Builder，最后再拼。
3. **日志**：用参数化占位符，避免没打印也先把大串 `+` 出来。

#### 常见面试题

> **Q：单线程大量拼接为什么不用 StringBuffer？String 的 `+` 一定慢吗？**

**参考答案：** `StringBuffer` 的同步是多余代价。单条语句里的 `+` 通常已被编译器优化，不必手写 Builder 炫技；循环累加才必须 Builder/`join`。正确性优先：共享缓冲才谈线程安全。

---

### 练习目标：对比三种拼接并解释 `==`

```java
public class StringLab {
    static String plusLoop(int n) {
        String s = "";
        for (int i = 0; i < n; i++) {
            s = s + i;
        }
        return s;
    }

    static String builderLoop(int n) {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < n; i++) {
            sb.append(i);
        }
        return sb.toString();
    }

    public static void main(String[] args) {
        String a = "xy";
        String b = "x" + "y";
        String x = "x";
        String c = x + "y";
        System.out.println(a == b);
        System.out.println(a == c);
        System.out.println(a == c.intern());
    }
}
```

对 `n=10000` 比较两种 loop 的耗时数量级（`System.nanoTime` 即可）。解释 `a==b`、`a==c` 为何不同。

#### 练习验收标准

- [ ] 能说明 `b` 是编译期常量、`c` 不是
- [ ] 循环拼接改用 Builder 后耗时明显下降
- [ ] 没有用 `intern` 当业务缓存

---

## 小测验

---

### 题目 1

String 不可变的关键原因是：

A. 内部数组被 `final` 修饰，所以数组内容也不能改  
B. 类是 final，且不提供修改内部存储的方法  
C. 所有 String 都在栈上  
D. `hashCode` 被缓存所以不能变

---

### 题目 2

```java
String s1 = "java";
String s2 = new String("java");
String s3 = s2.intern();
```

在首次执行、池中原本没有其它代码 intern 过的前提下，哪项最准确？

A. `s1 == s2` 一定 true  
B. `s1 == s3` 为 true，`s1.equals(s2)` 为 true  
C. `intern` 会修改 `s2` 内部数组  
D. `s2 == s3` 一定 true，因为 intern 返回 this

---

### 题目 3

为什么在 `for` 循环里写 `message += line` 不合适？单线程应改用什么？什么情况下才考虑 `StringBuffer`？

---

## 学习策略说明

- **3 题全对**：明天进入异常体系，字符串处理里的 I/O 失败会用到它。
- **答对 2 题**：明天先口头复述常量池与 `new` 的差别。
- **答对 1 题或更少**：明天从 `a==b` / `a==c` 两组输出重新讲不可变。
