# Java 基础学习 — 第 1 天

> 每日约 60 分钟 | 主题：运行时模型 | 改写自 JavaGuide 2.1.3，对照 Java SE 21

---

## 今日知识点

---

### 知识点 1：JDK、JRE 与 JVM 分别干什么

#### 概念解释

把一次 Java 程序运行拆成三层，不要混用这三个缩写。

- **JVM（Java Virtual Machine）**：执行 **字节码** 的虚拟机。同一份 `.class` 在 Windows / Linux / macOS 上由各自的 JVM 实现来跑，这是「一次编译、到处运行」的技术前提。JVM 是**规范**；你日常碰到的 HotSpot 只是一种实现，还有 Eclipse OpenJ9 等。
- **JRE（Java Runtime Environment）**：运行已经编译好的程序所需的环境：JVM + 核心类库。只跑别人打好的包，理论上只要运行时。
- **JDK（Java Development Kit）**：给开发者的工具箱。它包含编译器 `javac`、调试器、`javap`、`jlink` 等，并且**包含**一套可用来运行程序的运行时。

从 **JDK 9** 起，发行形态改成模块系统 + `jlink`：不再强调「下载一个通用 JRE」，而是按应用依赖裁出定制运行时镜像。从 **JDK 11** 起，Oracle 也不再单独提供 JRE 安装包。工作中说「装个 JDK 21」通常就够编译和运行。

**关键术语**：

- **字节码**：`javac` 产出的 `.class`，面向 JVM 指令集，不面向某一颗 CPU。
- **类库**：`java.base` 等模块里的标准 API。反射、集合、并发都在这里，不在「JDK 工具」里。
- **jlink**：按模块生成只含所需模块的运行时，适合容器镜像瘦身。

#### Java 工程中的应用场景

1. **CI 镜像**：构建镜像装 JDK（要 `javac`），运行镜像用 `jlink` 裁剪后的运行时，不要把整份 JDK 打进生产镜像。
2. **排障**：`java -version` 看的是 **JVM 实现与版本**，不是「我写的是 Java 语言第几版」。语言级别由 `--release` / `maven.compiler.release` 控制。
3. **多语言上 JVM**：Kotlin / Scala 同样编译成字节码。线上崩溃栈里出现 `kotlin.` 包，说明跑在同一套 JVM 上，不是「装错了 JDK」。

```java
// 运行时能问到的是 JVM 与 Java 规范版本，不是「JDK 安装路径是否完整」
void printRuntime() {
    Runtime.Version v = Runtime.version();
    System.out.println("feature=" + v.feature());      // 如 21
    System.out.println("vm=" + System.getProperty("java.vm.name"));
}
```

#### 常见面试题

> **Q：生产服务器必须装 JDK 吗？只装 JRE 行不行？**

**参考答案（供教练判分，不要写进小测）：** 跑已经编译好的应用，理论上只要能执行字节码的运行时。现代发行版以 JDK 为主、用 `jlink` 出定制运行时；不要再按「JDK=开发、JRE=生产」的 JDK 8 口诀生搬。若运行期要编译（JSP、某些热加载），才需要完整 JDK 工具链。反射 API 在运行时类库里，**用反射不等于必须装 JDK**。

---

### 知识点 2：字节码与 JIT——代码如何变成机器指令

#### 概念解释

源码到执行通常是：

`Foo.java` → `javac` → `Foo.class`（字节码）→ JVM 加载 → **先解释执行** → 热点方法再交给 **JIT（Just-In-Time）** 编成机器码。

字节码的好处是可移植：换操作系统不必重编业务代码。代价是启动阶段有解释开销。HotSpot 用「二八定律」：少量热点方法吃掉大部分 CPU，值得花编译时间换执行速度；冷代码解释即可。

JVM 规范**不强制**必须有解释器或 JIT。GraalVM Native Image 等 **AOT（Ahead-of-Time）** 在构建期直接生成本地可执行文件，启动快、内存省，但失去部分基于剖析的动态优化，反射/动态代理往往要额外配置。基础课先掌握「字节码 + 可选 JIT」，把 AOT 当成部署选项而不是语言特性。

**关键术语**：

- **热点代码**：被频繁调用的方法或循环体，JIT 的主要目标。
- **解释执行**：按字节码逐条执行，启动快、稳态慢。
- **C1 / C2**：HotSpot 里两级 JIT（客户端编译更快、服务端优化更狠），分层编译会升层。

#### Java 工程中的应用场景

1. **压测才准**：刚启动的服务还在解释 + 编译，QPS 会爬坡。压测要先预热，否则数字是「冷启动」不是稳态。
2. **看真正在跑什么**：`javap -c Foo` 看字节码；线上用 `-XX:+PrintCompilation` 或 JFR 看哪些方法被编译。
3. **容器 CPU 限制**：JIT 本身占 CPU。超卖的核上，编译线程会和业务抢时间，表现为「刚扩容更慢」。

```java
public final class HotLoop {
    static long sum(int n) {
        long s = 0;
        for (int i = 0; i < n; i++) {
            s += i; // 热点循环，跑久了通常会被 JIT 编译
        }
        return s;
    }
}
```

#### 常见面试题

> **Q：为什么说 Java「编译与解释并存」？这和 C++ 一次编译成本地代码有何不同？**

**参考答案：** `javac` 把源码编译成**与 CPU 无关的字节码**（第一层编译）；运行时 JVM 可以解释这些字节码，再把热点编成本机机器码（第二层，JIT）。C++ 通常在构建期直接得到某平台的机器码。Java 用两层换来可移植和基于运行剖析的优化；换平台不必重编 `.class`，但启动期和峰值性能曲线与 AOT 语言不同。

---

### 知识点 3：版本、发行版与「跨平台」今天还值不值钱

#### 概念解释

面试常背「Java 最大优势是跨平台」。虚拟化、容器、多语言运行时普及之后，**跨平台仍在，但不再是选 Java 的第一理由**。更硬的资产是：稳定的语言规范、巨大的生态（Spring、JDK 本身）、以及「写一次字节码、多家 JVM 能跑」的兼容纪律。

另外分清三组名字：

| 说法 | 含义 |
|---|---|
| Java SE | 语言 + 标准库 + JVM 规范这一层，写后端业务主要在这一层 |
| Jakarta EE（原 Java EE） | 企业规范（Servlet、JPA 等），Spring 并不等于「用了 Java EE」 |
| Oracle JDK vs OpenJDK | 构建与支持合同不同；语言规范同一套。生产选谁看许可证与支持，不看「正版语法」 |

LTS 版本节奏：8 / 11 / 17 / 21 / 25。新项目默认对齐一档 LTS，而不是追每个六个月的功能版本。

#### Java 工程中的应用场景

1. **依赖声明**：`maven.compiler.release=21` 同时约束源码与字节码级别，避免在 JDK 21 上编译出只能在 21 跑、却声明 8 的事故。
2. **许可证**：Oracle JDK 的生产使用条款与发行渠道和 Temurin、阿里 Dragonwell、Amazon Corretto 不同，选型是法务+运维问题。
3. **特性开关**：语言预览特性（`--enable-preview`）不要默认开进生产；基础课用的语法都是已转正的。

```text
# 推荐：按发行版锁定大版本，而不是「本机装了什么就用什么」
java --version
# openjdk 21.x  —— 确认 feature 版本，而不是只看 vendor 营销名
```

#### 常见面试题

> **Q：Docker 已经跨平台了，Java 的 JVM 还有意义吗？**

**参考答案：** 容器解决的是**操作系统与依赖打包**；JVM 解决的是**同一份字节码在不同 OS/CPU 上的执行语义**。两者叠在一起：镜像里仍要选对 JDK/运行时版本。没有 JVM（或等价运行时），`.class` 不能直接当 Linux 可执行文件跑。跨平台从「拷贝 class 到另一台 PC」变成了「镜像里钉死运行时」，JVM 没有消失，只是被包进镜像。

---

### 练习目标：摸清本机到底在跑哪一套运行时

用本机 JDK 完成下面三步（10–15 分钟）：

```java
public class RuntimeProbe {
    public static void main(String[] args) {
        System.out.println("java.home=" + System.getProperty("java.home"));
        System.out.println("java.version=" + System.getProperty("java.version"));
        System.out.println("vm.name=" + System.getProperty("java.vm.name"));
        System.out.println("spec.version=" + System.getProperty("java.specification.version"));
        System.out.println("Runtime.version=" + Runtime.version());
    }
}
```

1. 用 `javac RuntimeProbe.java && java RuntimeProbe` 跑通。
2. 用 `javap -c RuntimeProbe` 看 `main` 的字节码，确认没有「源码一行对应一条机器指令」这种错觉。
3. 若本机有两个 JDK，改 `JAVA_HOME` 再跑一次，对比 `java.home` 是否真的切过去了。

#### 练习验收标准

- [ ] 能区分打印出来的 **VM 名** 与 **规范 feature 版本**
- [ ] `javap` 里能指出至少一条字节码指令（例如 `getstatic` / `invokevirtual`）
- [ ] 不把 `java.home` 当成「Maven 编译目标」

---

## 小测验

请回答 3 道题。本题答案以今日知识点原文为准。

---

### 题目 1

关于 JDK / JRE / JVM，哪一项最准确？

A. JVM 是 Oracle 公司的产品名，只有装了 Oracle JDK 才有 JVM  
B. JDK 一定包含用于编译的工具；现代发行版常常不再单独提供通用 JRE 安装包  
C. 使用反射必须安装完整 JDK，因为 `Class.forName` 属于开发工具  
D. JRE 包含 `javac`，所以生产环境装 JRE 就能编译源码

---

### 题目 2

「Java 编译与解释并存」主要指什么？

A. 一半团队用编译器，一半团队用解释器，按模块划分  
B. `javac` 生成平台无关字节码，运行时可以解释执行，热点再由 JIT 编成本机代码  
C. 每个 `.java` 文件必须同时保存 `.class` 和 `.exe`  
D. 解释器负责语法检查，编译器负责运行

---

### 题目 3

你们要把 Spring Boot 服务打进容器。同事说「Docker 已经跨平台，镜像里不必在意 JDK 发行版」。请指出这个说法的问题，并给出更稳妥的做法（发行版、Java 版本如何钉死）。

---

## 学习策略说明

- **3 题全对**：运行时模型清楚，明天进入类型系统（基本类型与包装类）。
- **答对 2 题**：明天会先用 30 秒对照「JDK vs 运行时 vs 字节码」，再讲新内容。
- **答对 1 题或更少**：明天从「一次 `java -version` 输出里每一项是什么」重新讲，并再做一次 `javap`。
