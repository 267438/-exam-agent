# Java 基础学习 — 第 4 天

> 每日约 60 分钟 | 主题：面向对象 | 改写自 JavaGuide 2.1.4

---

## 今日知识点

---

### 知识点 1：封装、继承、多态在工程里分别防什么错

#### 概念解释

- **封装**：对象自己管不变量。字段默认 `private`，只通过方法暴露「允许的变化」。不是「把 getter/setter 写全就叫面向对象」——若 setter 什么都收，封装是空的。
- **继承**：`is-a` 关系，子类复用并特化类型。Java 单继承类、可实现多接口。继承最贵的成本是**父类改动会拖子类**，所以优先组合（持有一个行为对象）而不是为了复用字段去继承。
- **多态**：同一引用类型，运行时走子类重写后的方法（动态分派）。编译期看引用类型能调哪些方法，运行期看对象实际类型调哪份实现。

```java
abstract class Price {
    abstract int fen();
}

final class MemberPrice extends Price {
    private final int fen;
    MemberPrice(int fen) {
        if (fen < 0) {
            throw new IllegalArgumentException("negative");
        }
        this.fen = fen;
    }

    @Override
    int fen() {
        return fen;
    }
}
```

`Price p = new MemberPrice(199); p.fen();` 是多态：`p` 的静态类型是 `Price`，实际调用 `MemberPrice.fen`。

#### Java 工程中的应用场景

1. **金额、状态机**：用封装挡住非法状态，而不是每个调用方自己 `if`。
2. **策略差异**：支付渠道、优惠算法用接口 + 多实现，调用方依赖接口（多态），不要 `if ("wx")` 铺开。
3. **继承用于框架回调**（`HttpServlet`、JUnit 测试基类）；业务领域模型更常「接口 + 组合」。

#### 常见面试题

> **Q：面向过程性能一定比面向对象高吗？**

**参考答案：** 不一定。性能差主要来自分配、虚调用是否被 JIT 内联、数据局部性，不是「用了 class 就慢」。可维护性差的面向过程代码一样会慢。不要用性能当拒绝 OOP 的理由，要用测量。

---

### 知识点 2：抽象类 vs 接口（含 Java 8+ 默认方法）

#### 概念解释

两者都能定义「子类型必须会什么」。差别要从**能不能持有状态、能不能多继承**看：

| | 抽象类 | 接口 |
|---|---|---|
| 实例字段 | 可以 | 只能是 `public static final` 常量（Java 8+ 还可有 private 方法辅助默认方法，但仍无实例状态） |
| 构造器 | 有，子类要 `super(...)` | 无 |
| 多继承 | 类只能 extends 一个 | 一个类可 implements 多个 |
| 方法 | 抽象或普通实例方法 | 抽象方法 + `default` + `static` + `private` |
| 访问控制 | 可用 protected 等 | 抽象方法隐式 public |

**怎么选：** 要共享代码又要共享字段 / 模板方法 → 抽象类。要描述能力（`Comparable`、`AutoCloseable`）、允许互不相干的类都来实现 → 接口。两者可同时用：抽象类实现接口，给半成品。

Java 8 的 `default` 方法让接口也能进化而不打碎所有实现类；若两个接口 default 方法签名冲突，实现类必须自己 override 说清楚。

#### Java 工程中的应用场景

1. **JDK 自己**：`List` 是接口，`AbstractList` 是抽象类，`ArrayList` 继承抽象类少写样板。
2. **Spring**：对外暴露接口，测试用假实现；不要让业务直接依赖抽象类里的 protected 字段。
3. **API 演进**：给接口加方法优先 `default`，或新接口继承旧接口；给抽象类加抽象方法会编译失败所有子类。

```java
interface Auditable {
    String actor();

    default String tag() {
        return "audit:" + actor();
    }
}
```

#### 常见面试题

> **Q：接口和抽象类都能有方法实现了，还要抽象类干什么？**

**参考答案：** 抽象类能保存实例状态、能定义非 public 成员、能在构造器里强制初始化顺序。接口表达能力契约、支持多实现。需要「一份带字段的半成品实现」时抽象类仍然更合适。

---

### 知识点 3：重载与重写

#### 概念解释

- **重载（overload）**：同一类中方法名相同、**参数列表不同**（个数、类型、顺序）。返回类型不同不能单独构成重载。在**编译期**根据静态类型选哪个重载。
- **重写（override）**：子类提供与父类实例方法相同的签名，运行期动态分派。须满足：访问权限不能更窄、返回类型协变合法、不能抛更宽的受检异常。用 `@Override` 让签错名立刻编译失败。

构造器可以重载，**不能重写**（构造器不是继承来的实例方法）。父类写了有参构造且没有无参构造时，子类必须显式 `super(...)`。一旦你写了任何构造器，编译器就不再赠送无参构造。

```java
class Printer {
    void print(String s) { }
    void print(int n) { }          // 重载
}

class JsonPrinter extends Printer {
    @Override
    void print(String s) { }       // 重写
}
```

陷阱：`print(null)` 在 `print(String)` 与 `print(Object)` 同时存在时，会选更具体的 `String`。`Integer`/`int` 重载再叠加装箱，是编译期规则，不是运行期多态。

#### Java 工程中的应用场景

1. **API**：给常用类型提供重载（`log(String)` / `log(String, Throwable)`），避免调用方先自己拼。
2. **equals**：必须是 `@Override public boolean equals(Object o)`。写成 `equals(User o)` 是重载，**不会**在 `HashMap` 里被调用。
3. **日志**：`logger.info("id=" + id)` vs `logger.info("id={}", id)` 是风格问题；与重载/重写无关，但别为了「重载一个 Object」破坏类型。

#### 常见面试题

> **Q：重写和重载谁是多态？构造器能重写吗？**

**参考答案：** 重写是运行时多态（动态分派）。重载是编译期根据静态类型解析，有人称为「编译期多态」，但日常说的多态指 override。构造器不能 override，可以 overload。

---

### 练习目标：用接口拆掉一个 if-else 报价

把下面伪代码改成 `Price` 接口 + 两个实现，调用方只依赖接口：

```java
// 不允许再保留这种分支
int quote(String vip, int fen) {
    if ("gold".equals(vip)) {
        return fen * 80 / 100;
    }
    return fen;
}
```

要求：非法金额在构造器拒绝；新增一种会员时**不改**调用方循环代码（只注册新实现）。

#### 练习验收标准

- [ ] 调用方没有 `if (vip)`
- [ ] 负数金额进不去对象
- [ ] 实现类方法上有 `@Override`

---

## 小测验

---

### 题目 1

要把「可关闭的资源」给文件、网络、数据库连接共同实现，更合适的是：

A. 接口（如 `AutoCloseable`）：跨层次的能力  
B. 抽象类，因为每种资源都要用一个字段保存文件描述符等状态  
C. 只能用枚举，每种资源用一个常量表示，便于统一关闭  
D. 必须同时继承抽象类和接口，才能实现多态，否则编译不过

---

### 题目 2

```java
class Super {
    void f(Object o) { }
}
class Sub extends Super {
    void f(String s) { }
}
Super x = new Sub();
x.f("a");
```

实际调用的是哪一个 `f`？为什么？

A. `Sub.f(String)`，因为运行时对象是 Sub  
B. 编译失败，子类方法签名与父类不一致，无法覆盖  
C. `Super.f(Object)`，重载按静态类型在编译期选定  
D. 两个方法都会被调用一次，结果再合并成一个

---

### 题目 3

有人把 `equals` 写成 `public boolean equals(User other)`。这在 `HashSet<User>` 里会导致什么现象？正确签名应满足哪些约束？

---

## 学习策略说明

- **3 题全对**：明天专攻 `equals`/`hashCode`，这是集合正确性的前提。
- **未全对**：留在今天。错题从明天起出现在待办。进入下一天时，讲义开头会列出还没稳住的题。
