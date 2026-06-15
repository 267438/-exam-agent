# API网关模块

<cite>
**本文引用的文件**
- [SecurityConfig.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/SecurityConfig.java)
- [JwtAuthenticationTokenFilter.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/jwt/JwtAuthenticationTokenFilter.java)
- [AccessInterceptor.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tsxredit/mj/config/access/AccessInterceptor.java)
- [AccessInterceptorConfig.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptorConfig.java)
- [GlobalExceptionHandler.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/GlobalExceptionHandler.java)
- [MjGlobalExceptionAdvice.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/exception/MjGlobalExceptionAdvice.java)
- [HttpQueryDataA1016.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/query/data/HttpQueryDataA1016.java)
- [ReportAction.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/ReportAction.java)
- [UnifiedSearchAction.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/UnifiedSearchAction.java)
- [PanoramicDashboardAction.java](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/PanoramicDashboardAction.java)
- [logback-spring.xml](file://tscredit-lixiaqu-platform-api/src/main/resources/logback-spring.xml)
- [pom.xml](file://pom.xml)
</cite>

## 目录
1. [引言](#引言)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖分析](#依赖分析)
7. [性能考虑](#性能考虑)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录](#附录)

## 引言
本文件面向API网关模块，系统化阐述统一入口管理、接口路由转发、参数校验处理、异常统一处理等核心能力的设计与实现要点。结合仓库中现有的安全过滤、拦截器、全局异常处理以及HTTP查询路由等组件，给出可落地的架构设计、请求处理流程、安全控制机制与性能优化策略，并提供部署配置、负载均衡与高可用保障建议，以及与各业务模块的集成与数据流转方案。

## 项目结构
本项目采用多模块聚合结构，API网关作为统一入口，负责对外暴露REST接口、统一鉴权、参数校验、异常处理与路由转发。安全控制与异常处理在用户中心模块中已有成熟实现，可直接复用；业务模块通过HTTP查询路由组件实现内部服务间通信。

```mermaid
graph TB
subgraph "API网关层"
GW_API["API模块<br/>PanoramicDashboardAction.java"]
end
subgraph "安全与治理"
SEC["安全配置<br/>SecurityConfig.java"]
JWT["JWT过滤器<br/>JwtAuthenticationTokenFilter.java"]
INT["访问拦截器<br/>AccessInterceptor.java"]
INT_CFG["拦截器配置<br/>AccessInterceptorConfig.java"]
GEX["全局异常处理<br/>GlobalExceptionHandler.java"]
GEX2["业务异常处理<br/>MjGlobalExceptionAdvice.java"]
end
subgraph "业务模块"
MJ_ACT["MJ模块控制器<br/>ReportAction.java / UnifiedSearchAction.java"]
MJ_HTTP["HTTP查询路由<br/>HttpQueryDataA1016.java"]
end
subgraph "基础设施"
LOG["日志配置<br/>logback-spring.xml"]
POM["构建配置<br/>pom.xml"]
end
GW_API --> MJ_ACT
MJ_ACT --> MJ_HTTP
SEC --> JWT
SEC --> INT
INT_CFG --> INT
GEX --> MJ_ACT
GEX2 --> MJ_ACT
LOG --> GW_API
POM --> GW_API
```

**图表来源**
- [PanoramicDashboardAction.java](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/PanoramicDashboardAction.java)
- [SecurityConfig.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/SecurityConfig.java)
- [JwtAuthenticationTokenFilter.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/jwt/JwtAuthenticationTokenFilter.java)
- [AccessInterceptor.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java)
- [AccessInterceptorConfig.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptorConfig.java)
- [GlobalExceptionHandler.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/GlobalExceptionHandler.java)
- [MjGlobalExceptionAdvice.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/exception/MjGlobalExceptionAdvice.java)
- [ReportAction.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/ReportAction.java)
- [UnifiedSearchAction.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/UnifiedSearchAction.java)
- [HttpQueryDataA1016.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/query/data/HttpQueryDataA1016.java)
- [logback-spring.xml](file://tscredit-lixiaqu-platform-api/src/main/resources/logback-spring.xml)
- [pom.xml](file://pom.xml)

**章节来源**
- [pom.xml:216-240](file://pom.xml#L216-L240)

## 核心组件
- 统一入口与路由转发
  - API模块控制器负责对外暴露REST接口，内部通过HTTP查询路由组件将请求转发到具体业务模块。
  - 示例：全景看板控制器、报告下载、统一检索等均体现统一入口与内部路由转发。
- 安全控制
  - 基于Spring Security的无状态会话策略，前置JWT过滤器解析令牌并加载用户上下文。
  - 白名单放行静态资源、登录前接口与Swagger等。
- 参数校验与异常处理
  - 全局异常处理器捕获参数校验、业务异常与通用异常，统一返回标准化响应。
- 日志与可观测性
  - 日志配置按环境输出，便于问题定位与审计。

**章节来源**
- [PanoramicDashboardAction.java:141-161](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/PanoramicDashboardAction.java#L141-L161)
- [ReportAction.java:35-85](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/ReportAction.java#L35-L85)
- [UnifiedSearchAction.java:1419-1447](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/UnifiedSearchAction.java#L1419-L1447)
- [SecurityConfig.java:126-136](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/SecurityConfig.java#L126-L136)
- [JwtAuthenticationTokenFilter.java:32-65](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/jwt/JwtAuthenticationTokenFilter.java#L32-L65)
- [GlobalExceptionHandler.java:1-95](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/GlobalExceptionHandler.java#L1-L95)
- [MjGlobalExceptionAdvice.java:21-57](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/exception/MjGlobalExceptionAdvice.java#L21-L57)

## 架构总览
API网关以“控制器-过滤器-拦截器-异常处理-日志”为主线，形成统一入口、统一鉴权、统一校验与统一异常的闭环。请求流经安全过滤与访问拦截后，进入控制器，控制器通过HTTP查询路由组件调用业务模块，最终统一返回结果。

```mermaid
sequenceDiagram
participant C as "客户端"
participant SEC as "安全配置(SecurityConfig)"
participant JWT as "JWT过滤器(JwtAuthenticationTokenFilter)"
participant CTRL as "API控制器(PanoramicDashboardAction)"
participant ACT as "业务控制器(ReportAction/UnifiedSearchAction)"
participant HTTP as "HTTP查询路由(HttpQueryDataA1016)"
participant EX as "异常处理(GlobalExceptionHandler/MjGlobalExceptionAdvice)"
C->>SEC : "HTTP请求"
SEC->>JWT : "前置过滤"
JWT-->>SEC : "设置用户上下文/放行"
SEC-->>CTRL : "进入控制器"
CTRL->>ACT : "业务调用"
ACT->>HTTP : "内部路由转发"
HTTP-->>ACT : "返回业务结果"
ACT-->>CTRL : "封装响应"
CTRL-->>C : "统一响应"
Note over CTRL,EX : "异常统一处理"
```

**图表来源**
- [SecurityConfig.java:142-186](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/SecurityConfig.java#L142-L186)
- [JwtAuthenticationTokenFilter.java:32-65](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/jwt/JwtAuthenticationTokenFilter.java#L32-L65)
- [PanoramicDashboardAction.java:141-161](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/PanoramicDashboardAction.java#L141-L161)
- [ReportAction.java:35-85](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/ReportAction.java#L35-L85)
- [UnifiedSearchAction.java:1419-1447](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/UnifiedSearchAction.java#L1419-L1447)
- [HttpQueryDataA1016.java:41-65](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/query/data/HttpQueryDataA1016.java#L41-L65)
- [GlobalExceptionHandler.java:1-95](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/GlobalExceptionHandler.java#L1-L95)
- [MjGlobalExceptionAdvice.java:21-57](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/exception/MjGlobalExceptionAdvice.java#L21-L57)

## 详细组件分析

### 统一入口与路由转发
- API控制器集中暴露对外接口，内部通过HTTP查询路由组件将请求转发到具体业务模块，实现“统一入口、内部路由”的解耦。
- 典型场景包括：生命力全景指标统计、报告下载、统一检索等。

```mermaid
flowchart TD
Start(["请求进入"]) --> Validate["参数校验"]
Validate --> Route{"路由选择"}
Route --> |报告| Report["ReportAction"]
Route --> |检索| Search["UnifiedSearchAction"]
Route --> |看板| Dashboard["PanoramicDashboardAction"]
Report --> Forward["HTTP查询路由转发"]
Search --> Forward
Dashboard --> Forward
Forward --> Resp["组装响应返回"]
```

**图表来源**
- [PanoramicDashboardAction.java:141-161](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/PanoramicDashboardAction.java#L141-L161)
- [ReportAction.java:35-85](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/ReportAction.java#L35-L85)
- [UnifiedSearchAction.java:1419-1447](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/UnifiedSearchAction.java#L1419-L1447)
- [HttpQueryDataA1016.java:41-65](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/query/data/HttpQueryDataA1016.java#L41-L65)

**章节来源**
- [PanoramicDashboardAction.java:141-161](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/PanoramicDashboardAction.java#L141-L161)
- [ReportAction.java:35-85](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/ReportAction.java#L35-L85)
- [UnifiedSearchAction.java:1419-1447](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/UnifiedSearchAction.java#L1419-L1447)
- [HttpQueryDataA1016.java:41-65](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/query/data/HttpQueryDataA1016.java#L41-L65)

### 安全控制机制
- 无状态会话：禁用Cookie会话，采用JWT令牌。
- 白名单放行：静态资源、登录前接口、Swagger等免鉴权。
- 前置过滤：JWT过滤器解析令牌，加载用户上下文，失败时标记未登录状态。

```mermaid
classDiagram
class SecurityConfig {
+configure(WebSecurity)
+configure(HttpSecurity)
+passwordEncoder()
+filterSecurityInterceptor()
}
class JwtAuthenticationTokenFilter {
+doFilterInternal()
}
class AccessInterceptor {
+preHandle()
+postHandle()
+afterCompletion()
}
class AccessInterceptorConfig {
+addInterceptors()
}
SecurityConfig --> JwtAuthenticationTokenFilter : "前置过滤"
SecurityConfig --> AccessInterceptor : "权限拦截"
AccessInterceptorConfig --> AccessInterceptor : "注册拦截器"
```

**图表来源**
- [SecurityConfig.java:122-186](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/SecurityConfig.java#L122-L186)
- [JwtAuthenticationTokenFilter.java:32-65](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/jwt/JwtAuthenticationTokenFilter.java#L32-L65)
- [AccessInterceptor.java:106-133](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java#L106-L133)
- [AccessInterceptorConfig.java:19-27](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptorConfig.java#L19-L27)

**章节来源**
- [SecurityConfig.java:126-136](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/SecurityConfig.java#L126-L136)
- [JwtAuthenticationTokenFilter.java:32-65](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/jwt/JwtAuthenticationTokenFilter.java#L32-L65)
- [AccessInterceptor.java:106-133](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java#L106-L133)
- [AccessInterceptorConfig.java:19-27](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptorConfig.java#L19-L27)

### 参数校验与异常统一处理
- 参数校验：约束违规异常统一捕获并返回明确提示。
- 业务异常：业务逻辑异常与通用异常分别处理，生产环境隐藏细节，开发环境保留详细日志。
- 统一响应：异常处理器返回标准化响应体，便于前端统一处理。

```mermaid
flowchart TD
A["进入控制器"] --> B["参数绑定与校验"]
B --> C{"校验通过?"}
C --> |否| D["抛出约束违规异常"]
C --> |是| E["调用业务逻辑"]
E --> F{"发生业务异常?"}
F --> |是| G["抛出业务异常"]
F --> |否| H["返回成功响应"]
D --> I["GlobalExceptionHandler捕获"]
G --> J["MjGlobalExceptionAdvice捕获"]
I --> K["统一错误响应"]
J --> K
```

**图表来源**
- [GlobalExceptionHandler.java:17-95](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/GlobalExceptionHandler.java#L17-L95)
- [MjGlobalExceptionAdvice.java:21-57](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/exception/MjGlobalExceptionAdvice.java#L21-L57)

**章节来源**
- [GlobalExceptionHandler.java:17-95](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/GlobalExceptionHandler.java#L17-L95)
- [MjGlobalExceptionAdvice.java:21-57](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/exception/MjGlobalExceptionAdvice.java#L21-L57)

### 日志与监控告警
- 日志配置：按环境输出，屏蔽无关包日志，突出关键模块。
- 建议：结合统一日志收集与告警平台，对异常与慢请求进行告警。

**章节来源**
- [logback-spring.xml:1-27](file://tscredit-lixiaqu-platform-api/src/main/resources/logback-spring.xml#L1-L27)

## 依赖分析
- 模块依赖：API模块依赖业务模块的HTTP查询路由组件，实现内部服务间通信。
- 安全依赖：安全配置与过滤器为所有控制器提供统一鉴权与权限控制。
- 异常依赖：全局异常处理与业务异常处理共同保证异常的统一出口。

```mermaid
graph LR
API["API模块控制器"] --> HTTP["HTTP查询路由组件"]
API --> SEC["安全配置/过滤器"]
API --> EX["全局异常处理"]
HTTP --> MJ["MJ业务模块"]
```

**图表来源**
- [PanoramicDashboardAction.java:141-161](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/PanoramicDashboardAction.java#L141-L161)
- [ReportAction.java:35-85](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/ReportAction.java#L35-L85)
- [UnifiedSearchAction.java:1419-1447](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/UnifiedSearchAction.java#L1419-L1447)
- [HttpQueryDataA1016.java:41-65](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/query/data/HttpQueryDataA1016.java#L41-L65)
- [SecurityConfig.java:142-186](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/SecurityConfig.java#L142-L186)
- [GlobalExceptionHandler.java:1-95](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/GlobalExceptionHandler.java#L1-L95)

**章节来源**
- [pom.xml:216-240](file://pom.xml#L216-L240)

## 性能考虑
- 无状态会话：避免会话存储开销，降低横向扩展复杂度。
- 过滤器链最小化：仅保留必要过滤器，减少请求链路开销。
- 异常快速失败：异常统一处理避免重复判断与分支。
- 日志分级：屏蔽低价值日志，降低I/O压力。
- 建议：引入限流、熔断与缓存策略，提升整体吞吐与稳定性。

## 故障排查指南
- 鉴权失败
  - 检查JWT过滤器是否正确解析令牌，确认白名单配置是否覆盖必要路径。
- 参数校验失败
  - 关注约束违规异常处理器的返回信息，定位必填参数缺失或格式错误。
- 业务异常
  - 生产环境查看异常处理器返回码与消息，开发环境开启详细日志。
- 日志定位
  - 检查日志配置与输出级别，确保关键路径日志可见。

**章节来源**
- [JwtAuthenticationTokenFilter.java:32-65](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/jwt/JwtAuthenticationTokenFilter.java#L32-L65)
- [SecurityConfig.java:126-136](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/securtiy/SecurityConfig.java#L126-L136)
- [GlobalExceptionHandler.java:17-95](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/GlobalExceptionHandler.java#L17-L95)
- [MjGlobalExceptionAdvice.java:21-57](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/exception/MjGlobalExceptionAdvice.java#L21-L57)
- [logback-spring.xml:1-27](file://tscredit-lixiaqu-platform-api/src/main/resources/logback-spring.xml#L1-L27)

## 结论
本API网关模块通过“统一入口、统一鉴权、统一校验、统一异常”实现高内聚、低耦合的架构设计。结合现有安全与异常处理组件，可快速构建稳定、可扩展的统一网关。建议在生产环境中进一步完善限流、熔断、缓存与监控告警体系，持续提升可用性与性能。

## 附录
- 部署配置
  - 构建资源配置：确保各环境配置文件与资源目录正确打包与过滤。
- 负载均衡与高可用
  - 建议：多实例部署 + 反向代理 + 健康检查 + 自动扩缩容。
- 监控告警
  - 建议：接入统一日志与指标平台，对异常率、延迟与错误码进行实时告警。

**章节来源**
- [pom.xml:216-240](file://pom.xml#L216-L240)