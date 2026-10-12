# Java 基础学习 — 第 5 天

> 每日约 60 分钟 | 主题：相等性 | 改写自 JavaGuide 2.1.4，对照 `Object` 契约

---

## 今日知识点

---

### 知识点 1：`==` 与 `equals` 比的不是同一件事

#### 概念解释

- **`==`**：比较操作数的值。对 primitive 就是数值/布尔；对引用类型就是**两个引用是否指向同一对象**（或都是 `null`）。Java 语言不把这解释成「物理地址运算符」，尽管实现上引用与地址相关。
- **`equals(Object)`**：`Object` 的默认实现就是 `==`。类重写后，表达的是**业务上是否同一个值**（例如两个 `String` 内容相同）。

基本类型没有 `equals`。包装类型、`String`、`List` 都重写了 `equals`。自己写的实体类如果没重写，`equals` 仍然是引用相等。

```java
String a = new String("ab");
String b = new String("ab");
String c = "ab";
String d = "ab";
// a == b  false（两个 new）
// c == d  true（字面量入池，见 Day 6）
// a.equals(b) true
```

`42 == 42.0` 为 true 是因为数值提升后比的是数值，与字符串无关。

#### Java 工程中的应用场景

1. **ID 比较**：数据库主键用 `Objects.equals(a, b)`，避免一边 null。
2. **枚举**：枚举常量是单例，`==` 合法且常见；仍可用 `equals`。
3. **断言**：测试业务相等用 `assertEquals`（走 `equals`），测「是不是缓存的同一个实例」才用 `==`。

#### 常见面试题

> **Q：`==` 比较引用类型是比地址吗？**

**参考答案：** 语言层面比的是引用值是否相同，即是否同一对象。把它说成「比内存地址」是实现直觉，面试若较真，用「同一对象」更准确。内容相不相等是 `equals` 的责任。

---

### 知识点 2：`hashCode` 契约——为什么改 equals 必须改它

#### 概念解释

`hashCode` 返回 `int`，供哈希表（`HashMap`/`HashSet`）决定桶。`Object` 的契约是：

1. 同一对象在一次运行里，`hashCode` 多次调用要一致（对象相等性所用的信息没变的前提下）。
2. **`equals` 为 true 的两个对象，`hashCode` 必须相同。**
3. `hashCode` 相同不必 `equals` 为 true（允许碰撞）。

只改 `equals` 不改 `hashCode`：两个「业务相等」的对象进 `HashMap` 会落到不同桶（或同桶也找不到），表现为「放进去取不出来」。

`Object.hashCode` 的具体算法是 JVM 实现（OpenJDK 有多种，不保证是地址）。不要写「hashCode 就是对象地址」。

```java
final class UserId {
    private final long value;

    @Override
    public boolean equals(Object o) {
        return o instanceof UserId uid && uid.value == value;
    }

    @Override
    public int hashCode() {
        return Long.hashCode(value);
    }
}
```

Java 16+ 可用 `instanceof` 模式匹配；也可用 `Objects.hash(value)`。

#### Java 工程中的应用场景

1. **Map 的键**：自定义键类型必须同时正确实现二者；字段变了还当键用，哈希桶会错乱——键应当不可变。
2. **Lombok `@Data` / record**：`record` 已按组件生成 `equals`/`hashCode`；普通类用 `@EqualsAndHashCode` 时想清楚哪些字段参与。
3. **持久化实体**：JPA 实体用数据库 id 做 equals 要处理「尚未 insert、id 为 null」的陷阱，很多团队只对值对象做值相等，实体用引用相等。

#### 常见面试题

> **Q：为什么 `equals` 为 true 时 `hashCode` 必须一样？反过来呢？**

**参考答案：** 哈希表先用 hash 找桶，再在桶内用 equals。equals 为 true 但 hash 不同，会进错桶，查不到。反过来 hash 相同只表示可能碰撞，必须再用 equals 区分，否则不同对象会被当成同一个键。

---

### 知识点 3：怎样写一份不容易翻车的 `equals`

#### 概念解释

推荐顺序：

1. `==` 判同一引用（快路径）。
2. `instanceof` 判类型（顺带挡住 `null`）。
3. 比较对相等性有意义的字段；浮点用 `Double.compare`；数组用 `Arrays.equals`。
4. 保持对称：`a.equals(b)` 与 `b.equals(a)` 同真同假。继承层次上「用 instanceof 比字段」容易破坏对称性，值对象优先 `final` 类或 `record`。
5. 与 `hashCode` 使用**同一组字段**。

```java
@Override
public boolean equals(Object o) {
    if (this == o) {
        return true;
    }
    if (!(o instanceof Money money)) {
        return false;
    }
    return fen == money.fen && currency.equals(money.currency);
}

@Override
public int hashCode() {
    return Objects.hash(fen, currency);
}
```

**不要**写 `equals(Money o)`（那是重载，集合不会调用）。**不要**在 `equals` 里抛 NPE（`null` 应返回 false）。

#### Java 工程中的应用场景

1. **值对象**（金额、邮箱、坐标）：值相等；用 `record` 少写样板。
2. **可变对象当 Map 键**：改字段等于改哈希，属于事故。
3. **测试**：为值对象补 `equals` 用例：同一值、不同值、null、不同类型、对称性。

#### 常见面试题

> **Q：`HashSet.add` 两个 `equals` 为 true 的对象，size 是多少？若没重写 hashCode 呢？**

**参考答案：** 契约完整时 size=1。没重写 hashCode 时，默认哈希几乎总不同，两个对象会都留下，size=2，且 `contains` 用另一个相等实例会失败。这就是契约被打破的现场。

---

### 练习目标：让 User 能当 HashMap 的键

```java
final class User {
    private final long id;
    private final String name;
    User(long id, String name) {
        this.id = id;
        this.name = name;
    }
}
```

1. 按 id 实现 `equals`/`hashCode`（name 不参与，模拟「改昵称不应变成另一个键」）。
2. 写测试：`map.put(new User(1,"a"), "x")` 然后 `map.get(new User(1,"b"))` 得到 `"x"`。
3. 故意只写 equals、注释掉 hashCode，观察测试失败。

#### 练习验收标准

- [ ] 使用 `@Override equals(Object)`
- [ ] `get` 用另一个实例能取到
- [ ] 能解释失败那一次是桶错了还是 equals 错了

---

## 小测验

---

### 题目 1

`Object` 默认的 `equals` 比较的是：

A. 所有字段的值是否都相等  
B. 引用是否指向同一个对象（`==` 的结果）  
C. `toString()` 是否相同  
D. `hashCode` 是否相同（hash 相同即相等）

---

### 题目 2

只重写 `equals`、不重写 `hashCode`，把对象放进 `HashMap` 当键，最典型的后果是：

A. `equals` 相等的两个实例可能落在不同桶里，放了取不出  
B. 编译失败，编译器会强制要求重写 `hashCode`  
C. JVM 会自动为对象补上一个正确的 `hashCode`  
D. 只会占用更多内存，查找结果仍然正确

---

### 题目 3

写出 `equals` 应遵守的两条与 `hashCode` 有关的规则，并指出 `public boolean equals(User u)` 为什么不够。

---

## 学习策略说明

- **3 题全对**：明天用相等性去理解 String 常量池（`==` 有时为 true 的真正原因）。
- **未全对**：留在今天。错题从明天起出现在待办。进入下一天时，讲义开头会列出还没稳住的题。
