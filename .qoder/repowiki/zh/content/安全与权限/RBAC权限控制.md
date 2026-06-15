# RBAC权限控制

<cite>
**本文引用的文件**
- [AccessValidator.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessValidator.java)
- [AccessInterceptor.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java)
- [AccessValidatorImpl.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java)
- [TaxesFilter.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/TaxesFilter.java)
- [建表_用户角色菜单.sql](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql)
- [init_role.sql](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/init_role.sql)
- [UserAuthorityMapper.xml](file://tscredit-lixiaqu-platform-user/src/main/resources/mapper/UserAuthorityMapper.xml)
- [RoleMenuMapper.xml](file://tscredit-lixiaqu-platform-user/src/main/resources/mapper/RoleMenuMapper.xml)
- [JwtUtil.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/utils/JwtUtil.java)
- [RoleMenuService.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/service/RoleMenuService.java)
- [UserAuthorityService.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/service/UserAuthorityService.java)
- [Access.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/Access.java)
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
本文件面向历下区信用平台，系统性阐述基于角色的访问控制（RBAC）实现方案。文档覆盖用户-角色-权限三层关系设计、权限元数据提取、访问决策管理与权限验证器实现原理，并提供权限配置示例、角色分配策略、权限继承机制说明，以及最佳实践、性能优化建议与常见问题解决方案。

## 项目结构
RBAC能力主要分布在两个子模块：
- 用户中心（权限元数据与基础服务）：负责角色、菜单、权限、用户额度等数据模型与服务。
- 业务模块（MJ）：通过拦截器与验证器实现运行时访问控制。

```mermaid
graph TB
subgraph "用户中心(权限元数据)"
URM["URM表: 角色/菜单/权限/用户额度"]
UA["UserAuthorityService<br/>UserAuthorityMapper"]
RM["RoleMenuService<br/>RoleMenuMapper"]
end
subgraph "业务模块(MJ)"
INT["AccessInterceptor<br/>@Access注解"]
VAL["AccessValidatorImpl"]
JWT["JwtUtil"]
end
INT --> VAL
VAL --> RM
VAL --> JWT
UA --> VAL
URM --> UA
URM --> RM
```

图表来源
- [AccessInterceptor.java:1-134](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java#L1-L134)
- [AccessValidatorImpl.java:1-86](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L1-L86)
- [建表_用户角色菜单.sql:1-179](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L1-L179)

章节来源
- [AccessInterceptor.java:1-134](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java#L1-L134)
- [AccessValidatorImpl.java:1-86](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L1-L86)
- [建表_用户角色菜单.sql:1-179](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L1-L179)

## 核心组件
- 访问拦截器与注解：通过拦截器读取控制器上的访问注解，统一执行登录、角色与权限校验。
- 权限验证器：基于JWT载荷中的角色ID，结合角色-菜单映射，判定当前请求是否具备所需权限。
- 权限元数据服务：提供用户权限查询、角色菜单查询等能力，支撑运行时决策。
- 数据模型：角色、菜单、权限、用户权限、角色-菜单关联、额度等。

章节来源
- [AccessValidator.java:1-15](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessValidator.java#L1-L15)
- [AccessInterceptor.java:1-134](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java#L1-L134)
- [AccessValidatorImpl.java:1-86](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L1-L86)
- [建表_用户角色菜单.sql:1-179](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L1-L179)

## 架构总览
RBAC运行时流程如下：
- 控制器方法或类上标注访问注解，声明所需的登录、角色与权限要求。
- 拦截器在请求进入时读取注解，依次执行登录校验、角色校验、权限校验。
- 权限校验通过JWT获取当前角色ID，从缓存或服务层加载该角色的权限集合，匹配请求所需权限。
- 若任一环节失败，根据是否Ajax请求返回相应状态或抛出异常。

```mermaid
sequenceDiagram
participant C as "客户端"
participant I as "AccessInterceptor"
participant V as "AccessValidatorImpl"
participant R as "RoleMenuService"
participant J as "JwtUtil"
C->>I : "HTTP请求"
I->>I : "读取@Access注解"
I->>V : "loginValidator(request)"
V->>J : "解析JWT获取角色ID"
J-->>V : "返回角色ID"
I->>V : "role(request, roles)"
V->>J : "解析JWT"
J-->>V : "返回角色ID"
I->>V : "privilegeValidator(request, privileges)"
V->>J : "解析JWT"
J-->>V : "返回角色ID"
V->>R : "selectRoleMenu(roleId, type)"
R-->>V : "返回权限列表"
V-->>I : "校验结果"
I-->>C : "放行或拒绝"
```

图表来源
- [AccessInterceptor.java:40-96](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java#L40-L96)
- [AccessValidatorImpl.java:41-73](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L41-L73)
- [JwtUtil.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/utils/JwtUtil.java)
- [RoleMenuService.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/service/RoleMenuService.java)

## 详细组件分析

### 访问注解与拦截器
- 注解用于声明控制器方法或类的访问要求，包括登录、角色与权限三类。
- 拦截器在preHandle阶段读取注解，按顺序执行登录、角色、权限校验；若校验失败，依据Ajax请求返回状态码或抛出异常。

```mermaid
flowchart TD
Start(["进入拦截器"]) --> Read["@Access注解读取"]
Read --> LoginCheck{"是否要求登录?"}
LoginCheck --> |是| DoLogin["loginValidator"]
LoginCheck --> |否| RoleCheck
DoLogin --> LoginOK{"登录成功?"}
LoginOK --> |否| AjaxLogin{"Ajax请求?"}
AjaxLogin --> |是| ReturnFalse["返回false"]
AjaxLogin --> |否| ThrowLogin["抛出登录异常"]
LoginOK --> |是| RoleCheck["role校验"]
RoleCheck --> RoleOK{"角色匹配?"}
RoleOK --> |否| AjaxRole{"Ajax请求?"}
AjaxRole --> |是| ReturnFalse
AjaxRole --> |否| ThrowRole["抛出权限不足异常"]
RoleOK --> |是| PrivCheck["privilege校验"]
PrivCheck --> PrivOK{"权限匹配?"}
PrivOK --> |否| AjaxPriv{"Ajax请求?"}
AjaxPriv --> |是| ReturnFalse
AjaxPriv --> |否| ThrowPriv["抛出权限不足异常"]
PrivOK --> |是| End(["放行"])
```

图表来源
- [AccessInterceptor.java:40-96](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java#L40-L96)
- [Access.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/Access.java)

章节来源
- [AccessInterceptor.java:1-134](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java#L1-L134)

### 权限验证器实现
- 登录校验：解析JWT，确保令牌有效。
- 角色校验：从JWT中获取当前角色ID，与注解声明的角色数组比对，同时内置“admin”兜底。
- 权限校验：从JWT获取角色ID，若本地缓存不存在则调用服务层加载该角色的权限列表；将权限列表扁平化为“权限片段集合”，与请求所需权限进行包含匹配。

```mermaid
classDiagram
class AccessValidator {
+loginValidator(request) boolean
+privilegeValidator(request, privilege) boolean
+role(request, role) boolean
}
class AccessValidatorImpl {
-userMenu : Map~String, String[]~
-roleMenuService : RoleMenuService
+loginValidator(...)
+privilegeValidator(...)
+role(...)
}
class RoleMenuService {
+selectRoleMenu(roleId, type) String[]
}
AccessValidator <|.. AccessValidatorImpl
AccessValidatorImpl --> RoleMenuService : "调用"
```

图表来源
- [AccessValidator.java:5-14](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessValidator.java#L5-L14)
- [AccessValidatorImpl.java:22-86](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L22-L86)
- [RoleMenuService.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/service/RoleMenuService.java)

章节来源
- [AccessValidatorImpl.java:1-86](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L1-L86)

### 权限元数据提取与存储
- 权限表：定义系统内所有权限ID、名称与排序。
- 用户权限表：记录用户拥有的权限及其内容，支持按用户维度扩展更细粒度的权限约束。
- 角色-菜单：菜单表含authority字段，角色-菜单关联表建立角色与菜单的映射，从而间接承载权限集合。

```mermaid
erDiagram
URMAUTHORITY {
varchar id PK
varchar name
double sort
}
URMAUTHORITY_CONTENT {
text authority_content
}
URMUSERAUTHORITY {
varchar user_id
varchar authority_id
text authority_content
}
URMMENU {
int id PK
varchar p_id
varchar name
varchar url
varchar type
varchar sort
varchar menu_code
varchar authority
varchar authority_info
varchar status
}
URMROLEMENU {
int id PK
varchar role_id
varchar menu_id
}
URMR_ROLE {
int id PK
varchar role_name
varchar role_code
varchar status
}
URMAUTHORITY ||--o{ URMUSERAUTHORITY : "拥有"
URMMENU ||--o{ URMROLEMENU : "被授予"
URMR_ROLE ||--o{ URMROLEMENU : "拥有"
```

图表来源
- [建表_用户角色菜单.sql:150-178](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L150-L178)
- [建表_用户角色菜单.sql:74-93](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L74-L93)
- [建表_用户角色菜单.sql:99-110](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L99-L110)
- [建表_用户角色菜单.sql:54-67](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L54-L67)

章节来源
- [UserAuthorityMapper.xml:5-25](file://tscredit-lixiaqu-platform-user/src/main/resources/mapper/UserAuthorityMapper.xml#L5-L25)
- [RoleMenuMapper.xml:6-37](file://tscredit-lixiaqu-platform-user/src/main/resources/mapper/RoleMenuMapper.xml#L6-L37)
- [建表_用户角色菜单.sql:150-178](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L150-L178)

### 角色分配策略与权限继承
- 角色初始化：提供初始化脚本，包含超级管理员、管理员、普通用户等角色。
- 角色-菜单继承：通过角色-菜单关联表，角色获得菜单集合，菜单的authority字段即为权限标识，形成“角色→权限”的继承链。
- 权限细化：用户权限表允许为特定用户赋予额外权限内容，实现“角色+用户”的叠加。

章节来源
- [init_role.sql:1-13](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/init_role.sql#L1-L13)
- [RoleMenuMapper.xml:6-14](file://tscredit-lixiaqu-platform-user/src/main/resources/mapper/RoleMenuMapper.xml#L6-L14)
- [建表_用户角色菜单.sql:167-178](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L167-L178)

### 权限配置示例
- 新增权限：在权限表插入一条记录，包含权限ID、名称与排序。
- 绑定角色：通过角色-菜单关联为角色授予菜单，菜单的authority字段即为该角色的权限标识。
- 授予用户：在用户权限表为用户绑定特定权限及权限内容，以满足个性化需求。

章节来源
- [建表_用户角色菜单.sql:150-178](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L150-L178)
- [建表_用户角色菜单.sql:99-110](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L99-L110)
- [UserAuthorityMapper.xml:16-25](file://tscredit-lixiaqu-platform-user/src/main/resources/mapper/UserAuthorityMapper.xml#L16-L25)

### 额度与配额
- 额度表定义系统内的额度类型与默认值。
- 用户额度表记录用户或角色的额度使用情况，可用于访问频次或操作次数的限制。

章节来源
- [建表_用户角色菜单.sql:117-147](file://tscredit-lixiaqu-platform-user/src/main/resources/SQL/建表_用户角色菜单.sql#L117-L147)

### 缓存与性能优化
- 角色权限缓存：验证器内部维护静态缓存，避免重复查询角色权限列表，降低数据库压力。
- 权限扁平化：将带分隔符的权限字符串拆分为片段集合，提升匹配效率。
- 建议：对热点角色权限进行预热，结合Redis持久化缓存，进一步降低延迟。

章节来源
- [AccessValidatorImpl.java:24-58](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L24-L58)

### 其他安全过滤器
- 税务接口缓存过滤器：对特定接口进行结果缓存，减少重复计算与外部调用，提高响应速度。
- 注意：该过滤器属于业务侧缓存优化，非RBAC核心权限控制组件。

章节来源
- [TaxesFilter.java:1-52](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/TaxesFilter.java#L1-L52)

## 依赖分析
- 拦截器依赖验证器接口，验证器实现依赖角色菜单服务与JWT工具。
- 验证器通过角色菜单服务获取权限集合，权限集合来源于菜单表的authority字段。
- 用户权限服务与用户权限表为用户提供细粒度权限扩展能力。

```mermaid
graph LR
INT["AccessInterceptor"] --> VALI["AccessValidatorImpl"]
VALI --> RM["RoleMenuService"]
VALI --> JWT["JwtUtil"]
RM --> MM["RoleMenuMapper.xml"]
VALI --> MM
UA["UserAuthorityService"] --> UAM["UserAuthorityMapper.xml"]
```

图表来源
- [AccessInterceptor.java:27-28](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java#L27-L28)
- [AccessValidatorImpl.java:25-32](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L25-L32)
- [RoleMenuMapper.xml:1-38](file://tscredit-lixiaqu-platform-user/src/main/resources/mapper/RoleMenuMapper.xml#L1-L38)
- [UserAuthorityMapper.xml:1-30](file://tscredit-lixiaqu-platform-user/src/main/resources/mapper/UserAuthorityMapper.xml#L1-L30)

章节来源
- [AccessInterceptor.java:1-134](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java#L1-L134)
- [AccessValidatorImpl.java:1-86](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L1-L86)

## 性能考虑
- 缓存优先：角色权限缓存可显著降低数据库查询次数，建议对高频角色进行预热。
- 匹配优化：权限字符串按分隔符拆分后进行集合匹配，避免逐条全量扫描。
- 数据库索引：权限表与用户权限表的主键与常用查询字段需建立合适索引，保障查询性能。
- 并发控制：在高并发场景下，注意缓存一致性与失效策略，避免脏读。
- 外部依赖：对外部接口的调用建议增加熔断与降级策略，防止雪崩效应。

## 故障排查指南
- 登录失败
  - 检查JWT是否正确下发与携带。
  - 确认拦截器是否正确读取注解并执行登录校验。
- 角色校验失败
  - 核对JWT中的角色ID与系统内角色定义是否一致。
  - 确认注解中声明的角色数组是否包含当前角色。
- 权限校验失败
  - 检查角色-菜单关联是否正确。
  - 确认菜单authority字段是否为空且状态有效。
  - 核查权限集合扁平化逻辑是否覆盖到所需权限片段。
- Ajax请求无响应
  - 拦截器对Ajax请求返回false或设置session状态头，前端需据此处理登录态。
- 缓存命中率低
  - 检查角色权限缓存是否生效，确认角色ID作为缓存键是否唯一。
  - 对热点角色进行预热，避免冷启动抖动。

章节来源
- [AccessInterceptor.java:50-96](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/config/access/AccessInterceptor.java#L50-L96)
- [AccessValidatorImpl.java:41-73](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L41-L73)

## 结论
本RBAC实现以“角色-菜单-权限”为核心，通过拦截器与验证器在运行时完成访问控制，配合权限元数据与缓存策略，既保证了灵活性，也兼顾了性能。建议在生产环境中完善权限审计、缓存预热与异常监控，持续优化权限匹配与查询路径。

## 附录
- 最佳实践
  - 明确权限最小化原则，按需授予角色与菜单。
  - 使用注解集中声明访问要求，避免分散校验逻辑。
  - 对热点角色权限进行缓存预热，定期清理无效缓存。
  - 建立权限变更审批流程，确保变更可追溯。
- 常见问题
  - 权限不生效：检查菜单状态、authority字段与角色-菜单关联。
  - 性能瓶颈：关注数据库慢查询与缓存命中率，必要时引入Redis持久化缓存。
  - 前端无提示：确认拦截器对Ajax请求的响应头设置与前端处理逻辑。