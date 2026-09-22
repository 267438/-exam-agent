# Java 基础学习 — 第 3 天

> 每日约 60 分钟 | 主题：值传递 | 改写自 JavaGuide 2.1.14，对照 JLS 对实参求值的定义

---

## 今日知识点

---

### 知识点 1：Java 只有值传递

#### 概念解释

方法调用时，实参被**求值**，求值结果的**拷贝**交给形参。这就是值传递（pass-by-value）。

- 实参是 primitive：拷贝的是那一个位模式（例如 `int` 的 32 位）。
- 实参是对象引用：拷贝的是**引用值**（指向哪个对象），不是把对象再克隆一份，也不是把调用方的那个变量「别名」过去。

Java **没有** C++ 那种引用传递（形参成为实参本身、对形参 `=` 赋值会改掉调用方变量）。因此口诀是：**只有值传递；传递引用类型时，传递的是引用的值。**

```java
static void swap(int a, int b) {
    int t = a;
    a = b;
    b = t;
}

int x = 10, y = 20;
swap(x, y);
// x 仍是 10，y 仍是 20：被交换的是拷贝
```

#### Java 工程中的应用场景

1. **工具方法想「交换两个变量」**：做不到。返回一对值、或换一个可变容器（数组、对象字段）。
2. **API 设计**：需要输出多个结果时用返回对象 / `record`，不要指望 `void foo(int a)` 能写回调用方的 `a`。
3. **与 JNI/C++ 同事对齐术语**：他们说的 reference 和 Java 的引用值不是同一套调用约定。

#### 常见面试题

> **Q：为什么有人说 Java 是引用传递？错在哪？**

**参考答案：** 他们观察到「方法里改了对象字段，外面看得见」，误把「共享同一个对象」当成「传递了变量本身」。方法里若执行 `param = new Thing()`，调用方变量不会指向新对象——这正是值传递的判据。引用传递语言里，重绑定形参会改变实参变量。

---

### 知识点 2：改对象状态 vs 重绑定引用

#### 概念解释

把引用拷贝进去之后，形参和实参**指向同一对象**。因此：

- 通过形参调用 setter、往 `List` 里 `add`：调用方能看见，因为改的是那一个对象。
- 对形参做 `=` 指向另一个对象：只改了形参这份拷贝，调用方引用不变。

```java
static void rename(StringBuilder sb) {
    sb.append("!");      // 可见：同一个 StringBuilder
    sb = new StringBuilder("x"); // 不可见：重绑定的是拷贝
}

StringBuilder name = new StringBuilder("Ada");
rename(name);
// name 是 "Ada!"，不是 "x"
```

数组、集合、自定义对象都遵守同一条：共享可变对象 ≠ 引用传递。

#### Java 工程中的应用场景

1. **防御拷贝**：方法若把入参 `List` 存进字段，调用方随后还能 `add`，造成「悄悄变了」。入参应 `List.copyOf` 或拷进自己的 `ArrayList`。
2. **清列表**：`clear(list)` 若内部 `list = new ArrayList<>()`，调用方列表不会空。应 `list.clear()`。
3. **不可变对象**：`String` 没有能改内部的方法，方法里 `s = s + "x"` 一定只影响局部引用。

#### 常见面试题

> **Q：传递 `String` 和传递 `StringBuilder`，外面为什么表现不一样？**

**参考答案：** 都是传递引用的拷贝。`String` 不可变，方法里只能重绑定局部引用；`StringBuilder` 可变，`append` 改的是共享对象。差别在对象可变性，不在传递模式。

---

### 知识点 3：面试里最容易混的三个例子

#### 概念解释

用同一套规则读下面三类题，不要各背各的答案。

1. **交换两个 `int`**：永远换不了调用方变量。
2. **交换两个对象引用**（`swap(a, b)` 里 `tmp=a; a=b; b=tmp`）：同样换不了调用方的两个变量；只能交换它们指向的对象的**内容**（若对象可变）。
3. **`User u` 改 `u.setName`**：看得到；`u = new User()`：看不到。

再叠加装箱：`void add(Integer n) { n = n + 1; }` 不会增加调用方的 `Integer` 变量——拆箱、加一、装箱后的新引用只赋给形参。

#### Java 工程中的应用场景

1. **写单元测试**：断言「方法是否修改了入参对象」要先看方法契约。纯函数应不修改入参；若修改，必须在 Javadoc 写清。
2. **并发**：多个方法持有同一可变对象的引用拷贝，就是共享可变状态，需要同步或改不可变设计。值传递**不提供**隔离。
3. **Optional / 返回新对象**：想表达「算出新值」，返回新实例，不要靠改入参。

```java
record Point(int x, int y) {
    Point moved(int dx, int dy) {
        return new Point(x + dx, y + dy); // 不修改「自己」
    }
}
```

#### 常见面试题

> **Q：`swap(Integer a, Integer b)` 能交换两个 Integer 变量吗？**

**参考答案：** 不能。形参拿到的是引用拷贝，`a = b` 只改形参。`Integer` 不可变，也无法通过改内部字段达到「交换」。要交换，请用数组、可变 holder，或返回 `record` 一对值。

---

### 练习目标：亲手证明「重绑定不可见、改状态可见」

```java
public class PassByValueLab {
    static void rebind(StringBuilder sb) {
        sb = new StringBuilder("rebound");
    }

    static void mutate(StringBuilder sb) {
        sb.append("-mutated");
    }

    public static void main(String[] args) {
        StringBuilder a = new StringBuilder("base");
        StringBuilder b = new StringBuilder("base");
        rebind(a);
        mutate(b);
        System.out.println("a=" + a);
        System.out.println("b=" + b);
    }
}
```

先默写你认为的输出，再运行对照。把「为什么」用两句话写在注释里。

#### 练习验收标准

- [ ] 能预测 `a`、`b` 的内容
- [ ] 注释里不用「引用传递」这个词描述 Java
- [ ] 能改写出一个真正清空调用方 `List` 的方法

---

## 小测验

---

### 题目 1

Java 方法参数传递的正确说法是：

A. 基本类型值传递，对象引用传递  
B. 一律值传递；引用类型拷贝的是引用值  
C. 一律引用传递，所以形参赋值等于改实参  
D. 只有数组是引用传递，其它对象是值传递

---

### 题目 2

```java
void foo(StringBuilder sb) {
    sb.append("1");
    sb = new StringBuilder("2");
    sb.append("3");
}
StringBuilder s = new StringBuilder("0");
foo(s);
```

调用结束后 `s.toString()` 是什么？

A. `0`  
B. `01`  
C. `23`  
D. `0123`

---

### 题目 3

同事实现 `void increment(Integer counter)`，方法体是 `counter = counter + 1;`，并声称这样就能给调用方的计数 +1。请说明运行时实际发生了哪几步，以及正确的 API 该怎么设计。

---

## 学习策略说明

- **3 题全对**：明天用同一套「引用值」去讲封装、继承、多态。
- **答对 2 题**：明天上课前先把 `rebind` / `mutate` 两段再画一次箭头。
- **答对 1 题或更少**：明天从 `swap(int)` 现场跑，再引入对象。
