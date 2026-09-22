# Java 基础学习 — 第 9 天

> 每日约 60 分钟 | 主题：泛型与通配符 | 改写自 JavaGuide 2.1.2，行为以 Java 8+ 为准

---

## 今日知识点

---

### 知识点 1：泛型要解决的是编译期类型安全

#### 概念解释

泛型让容器和方法带上类型参数。`List<Person>` 在编译期拒绝 `add(String)`，取出时不必强转。三种形态：

- **泛型类** `class Box<T>`
- **泛型接口** `interface Generator<T>`
- **泛型方法** `<T> T first(List<T> xs)` —— 类型参数写在返回类型前面，与类是否泛型无关

JDK 7+ 可用菱形 `new ArrayList<>()`。不要用原始类型 `List`（擦除后的遗留），否则失去检查并收到 raw type 警告。

```java
class Box<T> {
    private T value;
    T get() { return value; }
    void set(T value) { this.value = value; }
}
```

#### Java 工程中的应用场景

1. **仓库接口**：`Repository<E, ID>` 避免每个实体复制 CRUD。
2. **工具方法**：`public static <T> T require(T v, String msg)`。
3. **回调**：`Function<T,R>`、`Comparator<T>` 全是泛型接口。

#### 常见面试题

> **Q：泛型只是为了少写强转吗？**

**参考答案：** 强转是表面。核心是把「错类型」提前到编译期。原始类型 `List` 能把 `Person` 和 `String` 混装，运行时 `ClassCastException` 才爆。泛型是安全网，不是语法糖炫耀。

---

### 知识点 2：类型擦除与桥方法

#### 概念解释

Java 泛型主要是**编译期**机制。编译后类型参数被擦除：无界 `T` 变成 `Object`，`T extends Number` 变成 `Number`。运行时 `List<String>` 与 `List<Integer>` 是同一个类 `List`。因此：

- 不能 `new T()`、不能创建 `T[]`（可 `Array.newInstance`，但危险）。
- 不能用 `T` 当 `catch` 类型。
- 不能 overload 仅靠泛型参数不同的方法（擦除后签名相同）。
- `instanceof List<String>` 非法，只能 `instanceof List<?>`。

若子类把父类的泛型参数固定成具体类型（`class StringBox extends Box<String>`），编译器会生成 **桥方法**：擦除后的 `Object get()` 转调 `String get()`，以保持覆写在字节码层面成立。

```java
List<String> a = new ArrayList<>();
List<Integer> b = new ArrayList<>();
a.getClass() == b.getClass(); // true
```

#### Java 工程中的应用场景

1. **反射**：运行时拿不到 `T` 是什么，框架才用 `TypeToken` / Super Type Token 或让你传入 `Class<T>`。
2. **序列化 JSON**：`List<User>` 需要额外的类型信息，单靠 `List.class` 会丢 User。
3. **不要与数组混用**：数组是协变且运行时知成分类型，泛型是不变且擦除——这是 `ArrayStoreException` vs 编译错误的差别。

#### 常见面试题

> **Q：为什么 `Node<Circle>` 不能赋给 `Node<Shape>`？擦除后不都是 Node 吗？**

**参考答案：** 若允许，你就能通过 `Node<Shape>` 往里放 `Rectangle`，再从原来的 `Node<Circle>` 取出时炸。泛型**不变**是为了安全。擦除发生在编译之后；赋值检查发生在编译之时。`ChildNode<Circle>` 赋给 `Node<Circle>` 可以，因为这是继承，类型参数相同。

---

### 知识点 3：通配符与 PECS

#### 概念解释

- `? extends T`：**上界**。能安全**读**成 `T`，除 `null` 外不能往里写（编译器不知道实际是哪个子类）。
- `? super T`：**下界**。能**写** `T`（及 T 的子类），读出来只能当 `Object`。
- `?`：无界，基本只能当 `Object` 读。

**PECS：Producer Extends, Consumer Super。** 从结构里取（生产者）用 extends；往结构里放（消费者）用 super。`Collections.copy(List<? super T> dest, List<? extends T> src)` 是教科书。

`T extends Foo` 声明的是**类型参数**；`? extends Foo` 是**通配符实参**，出现在变量/参数位置。`Class<?>` 消除 raw type 警告，因为 `Class` 本身是泛型。

```java
static double sum(List<? extends Number> xs) {
    double s = 0;
    for (Number n : xs) {
        s += n.doubleValue();
    }
    return s;
}

static void addInts(List<? super Integer> xs) {
    xs.add(1);
}
```

#### Java 工程中的应用场景

1. **API 入参**：只读列表用 `List<? extends T>`，让 `List<Integer>` 能传给吃 `Number` 的方法。
2. **只写缓冲**：`List<? super T>`。
3. **不要**在返回类型上随便用通配符，调用方会很难用；返回具体 `List<T>` 更友好。

#### 常见面试题

> **Q：PECS 怎么记？`List<? extends Number>` 为什么不能 `add(1)`？**

**参考答案：** 取用 extends，放入用 super。这个 List 实际可能是 `List<Double>`，往里 add Integer 会破坏类型。编译器禁止写入（null 除外）。读取则保证是 Number。

---

### 练习目标：写一个 copy 方法并让错误写法编译失败

```java
static <T> void copy(List<? super T> dest, List<? extends T> src) {
    for (T item : src) {
        dest.add(item);
    }
}
```

尝试：① `copy(shapeList, circleList)` 在 `Circle extends Shape` 时能否通过；② 把 dest 改成 `List<? extends T>` 看编译器如何拦；③ 确认 `Node<Circle> nc; Node<Shape> ns = nc;` 不能编译。

#### 练习验收标准

- [ ] 能口述 PECS
- [ ] 能解释擦除后 `List<String>` 与 `List<Integer>` 是同一 class
- [ ] 没有使用原始类型 `List`

---

## 小测验

---

### 题目 1

Java 泛型擦除后，`List<String>` 与 `List<Integer>`：

A. 运行时是两个不同的类  
B. 运行时是同一个 `List` 类，类型参数在编译期被检查  
C. 擦除后仍保留 String/Integer 信息，所以 `instanceof List<String>` 合法  
D. 只有 Android 擦除，标准 JDK 运行时保留泛型

---

### 题目 2

`List<? extends Number> xs` 上哪项合法？

A. `xs.add(1)`  
B. `xs.add(1.0)`  
C. `Number n = xs.get(0);`（列表非空时）  
D. `xs.add(new Object())`

---

### 题目 3

解释 PECS，并用 `Collections.copy` 的两个参数说明 dest 与 src 各自该用 extends 还是 super。

---

## 学习策略说明

- **3 题全对**：明天用「类型安全」去约束金额，不要再用 double。
- **答对 2 题**：明天先画 `? extends` 不能 add 的反例。
- **答对 1 题或更少**：明天从 `List` raw type 的 ClassCastException 现场开始。
