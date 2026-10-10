# Java 基础学习 — 第 10 天

> 每日约 60 分钟 | 主题：浮点、BigDecimal、金额 | 改写自 JavaGuide 2.1.1 / 2.1.7，对照 `BigDecimal` 规范

---

## 今日知识点

---

### 知识点 1：为什么金额不能用 double

#### 概念解释

`float`/`double` 是 **IEEE 754 二进制浮点**。很多十进制里「一位小数」（0.1）在二进制是无限循环，只能存近似值。这不是 Java 独有，所有二进制浮点语言都一样。

```java
System.out.println(1.0 - 0.9);       // 0.09999999999999998
System.out.println(0.1 + 0.1 + 0.1); // 0.30000000000000004
System.out.println(new BigDecimal(0.1));
// 0.1000000000000000055511151231257827021181583404541015625
```

`new BigDecimal(0.1)` 会把 **double 里已经错了的值** 原样展开，**不能**把精度找回来。金额、汇率、折扣禁止用 `double` 做业务计算，也禁止用 `double` 构造 `BigDecimal`。

#### Java 工程中的应用场景

1. **展示层**：UI 上的「0.1 元」在进入领域层之前就应变成分（整数）或十进制字符串。
2. **科学计算**：可以用 double，但要接受舍入；那不是账。
3. **JSON**：前端传来的金额用字符串或整数分，不要用 JSON number（很多语言同样是 IEEE 754）。

#### 常见面试题

> **Q：`BigDecimal` 能不能挽救 `new BigDecimal(0.1)`？**

**参考答案：** 不能。构造时误差已经在 double 里。必须用 `new BigDecimal("0.1")` 或 `BigDecimal.valueOf(0.1)`（后者走 double 的规范字符串，仍不如直接用十进制字符串稳）。金额场景只用字符串或整数分。

---

### 知识点 2：BigDecimal 的正确用法

#### 概念解释

`BigDecimal` 是不可变的十进制数，由**未缩放整数** + **scale**（小数点后位数）表示。常用操作：

- 创建：`new BigDecimal("1.00")` 或 `BigDecimal.valueOf(100, 2)`（100 分 → 1.00）。
- 运算：`add`/`subtract`/`multiply`/`divide`。除法必须给 **RoundingMode**，否则除不尽抛 `ArithmeticException`。
- 保留小数：`setScale(2, RoundingMode.HALF_UP)`。`BigDecimal.ROUND_*` 整数常量已过时，用 `RoundingMode`。
- **相等**：`equals` 比较 **数值和 scale**，`1` 与 `1.0` 的 `equals` 是 **false**。比大小、比「钱相不相等」用 **`compareTo == 0`**。

```java
BigDecimal a = new BigDecimal("1");
BigDecimal b = new BigDecimal("1.0");
a.equals(b);    // false
a.compareTo(b); // 0
```

#### Java 工程中的应用场景

1. **税率、汇率、利息**：过程量用 BigDecimal，每一步写明 scale 与舍入（银行家舍入还是 HALF_UP 是产品规则，不是技术偏好）。
2. **不要当可变计数器**：每次运算返回新对象；热点路径注意分配。
3. **数据库**：用 `DECIMAL(p,s)`，不要用 `FLOAT`。

#### 常见面试题

> **Q：`equals` 和 `compareTo` 对 BigDecimal 为何不一致？集合里当键会怎样？**

**参考答案：** `equals` 契约包含 scale，`compareTo` 只看数值。`1` 和 `1.0` 数值相等但 equals 为 false，因此不适合既当「钱相等」又当 HashMap 键——键会当成两个。金额相等判断一律 `compareTo`。

---

### 知识点 3：金额用 long 还是 BigDecimal——不是二选一

#### 概念解释

两件事要拆开：

| 问题 | 常见答案 |
|---|---|
| **怎么存已经确定最小单位的金额** | `long` 存分（或最小货币单位），库里 `BIGINT`，字段名带单位 |
| **怎么算还要多位小数的过程量** | `BigDecimal` + 明确舍入 |
| **接口怎么传** | 整数分或十进制字符串，避免二进制浮点 |

`long` 的风险：单位搞错（元当分）、`+` 静默溢出（用 `Math.addExact`）、以后要到「毫」就要改模型。`BigDecimal` 的风险：错误构造、忘记 scale、`equals` 当数值比。

同一系统可以同时用：订单实付 1999 分用 `long`；算折扣时 `price * rate` 用 BigDecimal，**最后再舍入成分**存回去。

```java
long priceCents = 1_999L;
long shippingCents = 500L;
long totalCents = Math.addExact(priceCents, shippingCents);
```

#### Java 工程中的应用场景

1. **支付、账本、余额**：最小单位整数，对账是整数加减。
2. **账单拆分、税率**：过程用 BigDecimal，入账前 round 到分。
3. **对外 API**：同时给 `amountCents` 与 `currency`，不要只给 `double amount`。

#### 常见面试题

> **Q：人民币金额必须用 BigDecimal 吗？**

**参考答案：** 不是。已规定精确到分的金额用 `long` 更简单、更快、无 scale 陷阱。需要中间小数或自定义舍入时用 BigDecimal。禁止用 double。两种类型可以共存，关键是单位和舍入规则写进领域模型，而不是「全公司只能有一种类型」。

---

### 练习目标：写一个不会用错的 Money

```java
public final class Money {
    private final long cents;

    public static Money ofYuan(String yuan) {
        // 用 BigDecimal 解析字符串，HALF_UP 到分，拒绝 double 构造
        throw new UnsupportedOperationException();
    }

    public Money plus(Money other) {
        return new Money(Math.addExact(this.cents, other.cents));
    }
}
```

补全：`ofYuan("19.99")` → 1999 分；`ofYuan` 拒绝多于两位小数或非法字符；`equals`/`hashCode` 按 cents。写测试：`0.1+0.2` 通过字符串路径得到 0.30 元而不是 0.3000...4。

#### 练习验收标准

- [ ] 没有任何 `double` 参与金额构造
- [ ] 相加使用 `addExact`
- [ ] 数值相等不用 `BigDecimal.equals` 当账本判断

---

## 小测验

---

### 题目 1

金额计算最不应该使用哪一种？

A. `double` 累加元，每笔金额直接相加得到总额  
B. `long` 表示分，金额全部按整数分存储  
C. `BigDecimal` 配合明确的 `RoundingMode` 处理  
D. 接口只传整数分，金额单位在接口里说明

---

### 题目 2

`new BigDecimal("1").equals(new BigDecimal("1.0"))` 的结果以及原因：

A. `true`，因为两个数值的大小完全相同，结果自然相等  
B. 编译失败，`BigDecimal` 不允许这样比较数值大小  
C. `false`，因为 `equals` 还比较 scale  
D. 抛 `ArithmeticException`，因为两个数值不一致

---

### 题目 3

什么场景用 `long` 存分，什么场景改用 `BigDecimal`？`new BigDecimal(0.1)` 为什么不能用在账上？

---

## 学习策略说明

- **3 题全对**：明天进入反射——框架如何在运行时碰到这些类型。
- **未全对**：留在今天。错题从明天起出现在待办。进入下一天时，讲义开头会列出还没稳住的题。
