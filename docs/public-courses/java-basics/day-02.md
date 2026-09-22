# Java 基础学习 — 第 2 天

> 每日约 60 分钟 | 主题：类型系统 | 改写自 JavaGuide 2.1.3，对照 JLS 5.1.7 与 Java SE 21

---

## 今日知识点

---

### 知识点 1：八种基本类型及其存储位置误区

#### 概念解释

Java 有 **8 种基本类型**（primitive），大小不随机器字长变化，这是可移植性的一部分：

| 类型 | 宽度 | 默认值（字段） | 注意 |
|---|---|---|---|
| `byte` / `short` / `int` / `long` | 8/16/32/64 位 | 0 / 0 / 0 / 0L | 整数字面量默认是 `int`，超出要加 `L` |
| `float` / `double` | 32/64 位 | 0f / 0d | 小数面量默认是 `double`，赋给 `float` 要加 `f` |
| `char` | 16 位 UTF-16 code unit | `'\u0000'` | 不是「一个用户眼里的汉字」；部分字符需两个 `char`（代理对） |
| `boolean` | 规范未规定宽度 | `false` | 不要按「1 位」去算对象布局 |

**存储位置不能背成「基本类型在栈、对象在堆」。**

- 局部变量里的 primitive：当前栈帧的局部变量表。
- 实例字段里的 primitive：对象的一部分，对象在堆（JIT 可能逃逸分析后消除分配，那是优化，不是语言模型）。
- 静态字段：属于类；HotSpot 在 JDK 8+ 把静态变量放在 Java 堆，类元数据在元空间。这是实现细节，面试说到「实现相关」即可。

#### Java 工程中的应用场景

1. **DTO / 实体字段**：可能为 `null` 的数量用包装类型；计数器、开关若语义上不可能缺省，用 primitive，避免 NPE。
2. **字面量坑**：`long id = 3000000000;` 编译失败，必须 `3000000000L`。
3. **char 与字符串**：不要用 `char` 做「一个汉字」的业务单位，用 `String` 或 code point API。

```java
class Counter {
    int hits;          // 字段默认 0，不是 null
    Integer nullable;  // 字段默认 null

    void bump() {
        int local = 1; // 局部变量必须赋值后才能读
        hits += local;
    }
}
```

#### 常见面试题

> **Q：基本类型一定存在栈上吗？**

**参考答案：** 不一定。局部 primitive 在栈帧；实例字段随对象在堆。静态字段的布局是 JVM 实现细节。把「基本类型=栈」当成绝对句会在讲对象布局、逃逸分析时立刻露馅。

---

### 知识点 2：包装类与缓存区间

#### 概念解释

八种基本类型对应包装类：`Byte Short Integer Long Float Double Character Boolean`。包装类是对象：可以是 `null`、能进集合与泛型、`==` 比的是引用而不是数值。

自动装箱走的是 `valueOf`，**不是** `new Integer(i)`。JLS 要求 `valueOf` 在 **-128～127** 区间返回缓存实例（`Integer` 的上限可用 `-XX:AutoBoxCacheMax` 调高，下限不能低于 -128）。`Byte/Short/Long` 同样缓存 -128～127；`Character` 缓存 0～127；`Boolean` 只有 `TRUE`/`FALSE`。**`Float`/`Double` 没有这种缓存。**

Java 9 起 `Integer(int)` 等构造器已弃用，Java 16 起标记为待删除。新代码只用 `valueOf` / 自动装箱 / `parseInt`。

```java
Integer a = 100;               // Integer.valueOf(100) → 缓存
Integer b = 100;
Integer c = 200;               // 默认不在缓存里，通常是新对象
Integer d = 200;
Integer e = Integer.valueOf(100);

// a == b  常见为 true（同一缓存实例）
// c == d  常见为 false（不要依赖）
// a == e  true
```

**规则：包装类型比数值，用 `equals` 或拆成 primitive，禁止用 `==` 当数值相等。**

#### Java 工程中的应用场景

1. **缓存踩坑**：`map.get(i)` 若 `i` 是 `Integer`，别指望 `== 1` 判断命中。
2. **配置项**：端口、超时用 `Integer` 才能表达「未配置」；用 `int` 则 0 与「没填」分不开。
3. **不要调大 AutoBoxCacheMax 当优化**：缓存是用内存换分配，乱加上限会吃堆。

#### 常见面试题

> **Q：`Integer a = 127; Integer b = 127; a == b` 是 true，改成 128 就可能是 false。为什么？能依赖吗？**

**参考答案：** 装箱调用 `Integer.valueOf`。JLS 保证 -128～127 缓存到同一实例，128 默认不保证。这是实现缓存，不是数值语义。生产代码把 `==` 当数值比较就是 bug，与面试题输出无关。

---

### 知识点 3：装箱拆箱与隐藏的 NPE、性能

#### 概念解释

- **装箱**：primitive → 包装，`Integer x = 3;` → `Integer.valueOf(3)`。
- **拆箱**：包装 → primitive，`int y = x;` → `x.intValue()`。`x == null` 时拆箱抛 **NPE**。

比较运算符遇到一边 primitive 一边包装时，通常**拆箱再比数值**（所以 `new Integer(5) == 5` 为 true，并不说明两个对象是同一个）。循环里反复装箱会产生大量短命对象，在热点路径上可测出分配压力。

```java
Integer maybe = null;
int x = maybe; // 拆箱 NPE，发生在 intValue()，不是「int 不能为 null」这句空话
```

#### Java 工程中的应用场景

1. **实体字段 `Integer status` + `status == 0`**：`status` 为 null 直接 NPE。应 `Integer.valueOf(0).equals(status)` 或先判空。
2. **Stream / 泛型 API** 全是包装类型，`mapToInt` 才回到 primitive，减少装箱。
3. **计数器**：热点用 `int`/`long` 或 `LongAdder`，不要在 tight loop 里用 `Integer` 累加。

```java
int sum = 0;
for (Integer n : list) { // n 可能 null
    sum += n;            // 拆箱 NPE
}
```

#### 常见面试题

> **Q：自动装箱一定调用 `new Integer` 吗？循环里 `i = i + 1`（`i` 为 `Integer`）会发生什么？**

**参考答案：** 装箱走 `valueOf`（可能命中缓存），不是构造器。`i = i + 1` 是拆箱、加一、再装箱，每次可能分配新对象（超出缓存时必然）。这既慢又可能 NPE。计数用 primitive。

---

### 练习目标：用测试钉死缓存与拆箱 NPE

```java
public class BoxingDrill {
    static boolean sameCachedInstance() {
        Integer a = 127;
        Integer b = 127;
        return a == b; // 观察：不要把结果写进业务判断
    }

    static int unwrap(Integer v) {
        return v; // 传入 null 时你的调用方会怎样？
    }
}
```

写 3 个单元测试（JUnit 即可）：① 127 装箱后 `==`；② 128 装箱后 `==` 不作为断言依据，改断言 `equals`；③ `unwrap(null)` 期望 NPE。

#### 练习验收标准

- [ ] 能说明 `==` 在包装类上比的是引用
- [ ] 测试覆盖 null 拆箱
- [ ] 代码里没有 `new Integer(...)`

---

## 小测验

---

### 题目 1

关于基本类型的存储，哪一项正确？

A. 所有 `int` 都在栈上，所有 `Integer` 都在堆上  
B. 局部 `int` 在栈帧；作为实例字段的 `int` 属于堆上的对象  
C. `boolean` 规范规定占用 1 位  
D. 静态 `int` 一定在元空间

---

### 题目 2

`Integer x = 100; Integer y = 100; Integer m = 200; Integer n = 200;` 在默认 JVM 参数下，下列叙述哪项最妥当？

A. `x == y` 与 `m == n` 都保证为 true，因为数值相等  
B. `x == y` 通常为 true 是缓存导致的；数值比较应使用 `equals` 或拆箱  
C. `Float` 也对 100f 做了同样的 -128～127 缓存  
D. `new Integer(100)` 与 `Integer.valueOf(100)` 一定是同一对象

---

### 题目 3

一段业务代码：`Integer count = dto.getCount(); if (count >= 0) { ... }`。在 `getCount()` 返回 `null` 时会发生什么？应如何改才同时保留「未填」语义？

---

## 学习策略说明

- **3 题全对**：明天进入值传递，把「引用」和今天的包装对象对上。
- **答对 2 题**：明天先口头走一遍装箱字节码（`valueOf` / `intValue`）。
- **答对 1 题或更少**：明天用 127/128/`null` 三组现场输出再讲值传递。
