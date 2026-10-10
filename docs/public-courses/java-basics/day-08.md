# Java 基础学习 — 第 8 天

> 每日约 60 分钟 | 主题：static / final / this / super | 改写自 JavaGuide 2.1.6

---

## 今日知识点

---

### 知识点 1：static 属于类型，不属于某个实例

#### 概念解释

`static` 字段和方法由**类**共享。用 `类名.成员` 调用；用实例点 static 能编译，但是误导，IDE 会警告。

常见用法：

1. **静态字段**：全局配置、计数器（并发下要用 `Atomic*` / `LongAdder`，不能只靠 `static int`）。
2. **静态方法**：无实例状态的工具函数。不能访问实例字段，因为没有 `this`。
3. **静态块**：类初始化时执行一次。顺序：静态字段/块按源码顺序 → 创建实例时实例块 → 构造器。
4. **静态内部类**：不持有外部类引用，可独立 `new Outer.Inner()`。非静态内部类隐式持有外部 `this`，容易泄漏。
5. **`import static`**：少用，会降低搜索性。

HotSpot JDK 8+：类元数据在元空间，静态变量在 Java 堆。面试说到「实现细节」即可，不要死背「静态变量在方法区」。

```java
final class IdSeq {
    private static final AtomicLong NEXT = new AtomicLong(1);

    static long next() {
        return NEXT.getAndIncrement();
    }
}
```

#### Java 工程中的应用场景

1. **工具类**：`Objects.requireNonNull`、`Collections.emptyList` 都是静态方法。
2. **单例**：静态字段持有实例是一种写法；更常见是枚举单例或容器（Spring）管生命周期。静态可变全局状态是测试的敌人。
3. **死锁初始化**：两个类的静态块互相引用可能导致类初始化死锁。保持静态块短、无 I/O。

#### 常见面试题

> **Q：静态方法为什么不能调用实例成员？静态内部类和外非静态内部类差在哪？**

**参考答案：** 静态上下文没有当前实例，也就没有 `this`。非静态内部类编译后持有外部类引用，创建依赖外部实例；静态内部类没有这个引用，不能直接用外部实例字段。

---

### 知识点 2：final 的三层含义

#### 概念解释

- **final 类**：不能被继承。`String`、`Integer` 都是，防止子类破坏契约。
- **final 方法**：不能被重写。早期 JVM 曾靠它做内联，**现在不需要为了性能把方法改成 final**。
- **final 变量**：只能赋值一次。primitive 是值不能改；引用是**不能改指向**，对象内容仍可能变。`final List<E> xs` 仍可 `xs.add`。只有满足 JLS「常量变量」条件的 final（primitive 或 String、编译期能算出来）才是编译期常量，才能当 `case` 标签、才能内联进其它类。

```java
final StringBuilder sb = new StringBuilder("a");
sb.append("b");     // 合法
sb = new StringBuilder(); // 编译失败
```

空白 final：字段在每个构造器里必须赋好；`static final` 必须在声明或静态块里赋好。

#### Java 工程中的应用场景

1. **不可变值对象**：字段全 final，类 final，不提供 mutator。
2. **方法参数**：写成 `final` 防手滑重绑定，风格问题，不是规范强制。
3. **安全**：不想被恶意子类改行为的类（权限相关）可 final；框架扩展点则不要 final。

#### 常见面试题

> **Q：final 修饰引用类型后对象就不可变了吗？final 方法现在还为了性能吗？**

**参考答案：** 否，只是引用不能换。对象不可变还要看有没有修改内部状态的方法。final 方法的内联优化现代 JIT 不依赖你手写 final，为性能加 final 是过时建议。

---

### 知识点 3：this 与 super

#### 概念解释

- **this**：当前实例。区分字段与参数（`this.name = name`），或 `this(...)` 调本类其它构造器。
- **super**：访问父类成员，或 `super(...)` 调父类构造器。

`this(...)` 与 `super(...)` 都必须是构造器**第一条语句**，因此两者不能同时出现。编译器在你没写 `this`/`super` 时会插入 `super()`，若父类没有无参构造就会编译失败。

静态方法里不能用 `this`/`super`：没有当前实例。`super` 也不是「指向父类对象的另一个引用」，只是语法形式。

```java
class Child extends Parent {
    private final int n;

    Child(int n) {
        super();
        this.n = n;
    }
}
```

#### Java 工程中的应用场景

1. **多层构造器**：公共校验放在最全的构造器，其它 `this(...)` 转发，避免复制。
2. **重写后仍要父类逻辑**：`override` 里调 `super.method()`（如 `equals` 链，要非常小心对称性）。
3. **Builder / 记录类**：record 已经生成构造，少手写 this/super。

#### 常见面试题

> **Q：构造器里 this() 和 super() 能同时写吗？为什么静态方法不能用它们？**

**参考答案：** 不能同时写，都必须独占第一句。静态方法没有当前实例，this/super 都无意义。

---

### 练习目标：用静态内部类写一个不可变 Point

```java
public final class Points {
    private Points() {}

    public static final class Point {
        private final int x;
        private final int y;
        // 构造器 + getter，禁止 setter
    }

    public static Point origin() {
        return new Point(0, 0);
    }
}
```

补全后验证：① 可不创建 `Points` 实例就 `new Points.Point(1,2)`；② `Point` 字段无法从外部修改；③ 给 `Point` 加一个错误的实例内部类写法，体会必须先有外部实例。

#### 练习验收标准

- [ ] `Point` 是静态内部类
- [ ] 字段 final 且无 setter
- [ ] 能说明为何静态方法里不能 `this.x`

---

## 小测验

---

### 题目 1

关于 static，哪项正确？

A. 静态方法可以通过 `this` 直接访问当前对象的实例字段  
B. 静态变量在所有 JVM 实现里都一定存放在元空间中  
C. 静态内部类不持有外部类实例的引用（无 `this$0`）  
D. 静态块每创建一个实例就执行一次，用来做对象初始化

---

### 题目 2

`final List<String> names = new ArrayList<>();` 之后：

A. 重新赋值 `names` 会编译失败，但 `add` 合法  
B. `names.add("a")` 编译失败  
C. 列表内容与引用都不能修改，`add` 也会报错  
D. `final` 只对 primitive 有效，这行本身非法

---

### 题目 3

父类只有 `Parent(String name)` 构造器。子类构造器需要同时调用父类构造器并调用自己的另一个重载构造器，能否做到？请说明构造器委托规则。

---

## 学习策略说明

- **3 题全对**：明天进入泛型，static/final 会在 `Collections.emptyList` 这类 API 上再见。
- **未全对**：留在今天。错题从明天起出现在待办。进入下一天时，讲义开头会列出还没稳住的题。
