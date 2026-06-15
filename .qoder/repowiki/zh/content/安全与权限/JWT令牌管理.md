# JWT令牌管理

<cite>
**本文引用的文件**
- [JwtUtil.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/utils/JwtUtil.java)
- [SsoLoginBeforeAction.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/action/SsoLoginBeforeAction.java)
- [IntegrationSsoProperties.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/IntegrationSsoProperties.java)
- [JwtVerifyService.java](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/JwtVerifyService.java)
- [application-user.properties](file://tscredit-lixiaqu-platform-user/src/main/resources/application-user.properties)
- [application-user-dev.properties](file://tscredit-lixiaqu-platform-user/src/main/resources/application-user-dev.properties)
- [AccessValidatorImpl.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java)
- [BaseAction.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/BaseAction.java)
- [EconomicCollectionAction.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/EconomicCollectionAction.java)
- [EconomicReportAction.java](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/EconomicReportAction.java)
- [PanoramaAction.java](file://tscredit-lixiaqu-platform-cyl/src/main/java/com/tscredit/cyl/action/PanoramaAction.java)
- [Constant.java](file://tscredit-lixiaqu-platform-cyl/src/main/java/com/tscredit/cyl/constant/Constant.java)
- [AiConversationAction.java](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/AiConversationAction.java)
- [GoodEntSearchAction.java](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/GoodEntSearchAction.java)
- [OAuth2对接使用文档.md](file://tscredit-lixiaqu-platform-user/src/main/resources/docs/OAuth2对接使用文档.md)
- [prompt-oauth2-client.md](file://tscredit-lixiaqu-platform-user/prompt-oauth2-client.md)
- [prompt-sso-callback-redirect.md](file://tscredit-lixiaqu-platform-user/prompt-sso-callback-redirect.md)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能考虑](#性能考虑)
8. [故障排除指南](#故障排除指南)
9. [结论](#结论)
10. [附录](#附录)

## 简介
本文件面向历下区信用平台的JWT令牌管理，系统性阐述令牌的生成、验证、刷新与失效机制；深入解析JWT工具类的实现原理、签名算法、过期时间管理与存储策略；给出配置参数、令牌格式说明与安全最佳实践；提供令牌获取、使用与刷新的完整流程示例及安全防护措施。

## 项目结构
历下区信用平台采用多模块架构，JWT相关能力主要集中在用户中心模块（platform-user），并在其他业务模块（mj、cyl、api）中广泛使用。关键位置如下：
- 用户中心模块：提供JWT工具类、SSO登录回调、SSO集成配置与JWT RS256验签服务
- 业务模块：在各Action中通过JwtUtil解析令牌，完成权限校验与用户识别
- 配置文件：application-user*.properties提供JWT与SSO相关配置

```mermaid
graph TB
subgraph "用户中心模块(platform-user)"
U_JWT["JwtUtil.java<br/>HS256签名/解析"]
U_SSO["SsoLoginBeforeAction.java<br/>SSO回调处理"]
U_PROP["IntegrationSsoProperties.java<br/>SSO配置"]
U_VERIFY["JwtVerifyService.java<br/>RS256验签(可选)"]
U_CFG["application-user*.properties<br/>JWT/SSO配置"]
end
subgraph "业务模块"
MJ_AV["AccessValidatorImpl.java"]
MJ_BASE["BaseAction.java"]
MJ_EC["EconomicCollectionAction.java"]
MJ_ER["EconomicReportAction.java"]
CY_PAN["PanoramaAction.java"]
API_AI["AiConversationAction.java"]
API_GES["GoodEntSearchAction.java"]
end
MJ_AV --> U_JWT
MJ_BASE --> U_JWT
MJ_EC --> U_JWT
MJ_ER --> U_JWT
CY_PAN --> U_JWT
API_AI --> U_JWT
API_GES --> U_JWT
U_SSO --> U_PROP
U_SSO --> U_VERIFY
U_JWT --> U_CFG
```

图表来源
- [JwtUtil.java:1-200](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/utils/JwtUtil.java#L1-L200)
- [SsoLoginBeforeAction.java:1-400](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/action/SsoLoginBeforeAction.java#L1-L400)
- [IntegrationSsoProperties.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/IntegrationSsoProperties.java#L1-L120)
- [JwtVerifyService.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/JwtVerifyService.java#L1-L120)
- [application-user.properties:1-200](file://tscredit-lixiaqu-platform-user/src/main/resources/application-user.properties#L1-L200)

章节来源
- [JwtUtil.java:1-200](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/utils/JwtUtil.java#L1-L200)
- [SsoLoginBeforeAction.java:1-400](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/action/SsoLoginBeforeAction.java#L1-L400)
- [IntegrationSsoProperties.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/IntegrationSsoProperties.java#L1-L120)
- [JwtVerifyService.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/JwtVerifyService.java#L1-L120)
- [application-user.properties:1-200](file://tscredit-lixiaqu-platform-user/src/main/resources/application-user.properties#L1-L200)

## 核心组件
- JWT工具类（HS256对称签名）：负责令牌生成、解析与过期校验
- SSO登录回调：完成授权码换取令牌、用户信息解析、本地令牌签发与302重定向
- SSO集成配置：定义SSO客户端、密钥、公钥与开关
- RS256验签服务（可选）：对上游认证服务的JWT进行验签与解析
- 业务模块集成：在各Action中通过JwtUtil解析请求头中的令牌，获取用户信息

章节来源
- [JwtUtil.java:1-200](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/utils/JwtUtil.java#L1-L200)
- [SsoLoginBeforeAction.java:1-400](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/action/SsoLoginBeforeAction.java#L1-L400)
- [IntegrationSsoProperties.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/IntegrationSsoProperties.java#L1-L120)
- [JwtVerifyService.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/JwtVerifyService.java#L1-L120)

## 架构总览
平台采用“SSO上游认证 + 本地HS256 JWT”的混合方案：
- 上游认证服务：使用RS256签发access_token（可选直接验签）
- 本地系统：使用HS256签发本地JWT供内部接口鉴权
- 回调处理：SSO回调完成后，302重定向至前端页面并携带本地JWT参数

```mermaid
sequenceDiagram
participant Browser as "浏览器"
participant SSO as "上游认证服务"
participant Backend as "SSO回调处理器"
participant LocalJWT as "本地JWT工具"
participant Frontend as "前端页面"
Browser->>SSO : "发起授权码流程"
SSO-->>Browser : "302重定向到回调地址"
Browser->>Backend : "携带code/state回调"
Backend->>Backend : "校验state/授权码"
Backend->>SSO : "用code换access_token"
alt "启用RS256验签"
Backend->>Backend : "使用RSA公钥验签access_token"
Backend->>Backend : "解析用户信息"
else "使用userinfo接口"
Backend->>SSO : "调用userinfo获取用户信息"
SSO-->>Backend : "返回用户信息"
end
Backend->>LocalJWT : "签发本地HS256 JWT"
LocalJWT-->>Backend : "返回本地JWT"
Backend-->>Browser : "302重定向到前端URL并附带JWT参数"
Browser->>Frontend : "加载前端页面"
Frontend->>Frontend : "解析URL参数中的JWT并保存"
```

图表来源
- [SsoLoginBeforeAction.java:1-400](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/action/SsoLoginBeforeAction.java#L1-L400)
- [JwtVerifyService.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/JwtVerifyService.java#L1-L120)
- [prompt-sso-callback-redirect.md:1-60](file://tscredit-lixiaqu-platform-user/prompt-sso-callback-redirect.md#L1-L60)

## 详细组件分析

### JWT工具类（HS256对称签名）
- 签名算法：HS256（HMAC-SHA256）
- 密钥来源：统一密钥常量（模块内常量或配置文件）
- 主要能力：
  - 生成本地JWT（含用户标识、过期时间等声明）
  - 从HTTP请求解析并验证JWT，返回用户信息
  - 过期时间管理（默认有效期）
  - 可选的IP地址校验（内部网络范围）

```mermaid
classDiagram
class JwtUtil {
+token(request) Map~String,Object~
+generateToken(payload) String
+validateToken(jwt) Map~String,Object~
+getIpAddr(request) String
+internalIp(ipLong) boolean
}
```

图表来源
- [JwtUtil.java:1-200](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/utils/JwtUtil.java#L1-L200)

章节来源
- [JwtUtil.java:1-200](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/utils/JwtUtil.java#L1-L200)
- [Constant.java:1-25](file://tscredit-lixiaqu-platform-cyl/src/main/java/com/tscredit/cyl/constant/Constant.java#L1-L25)

### SSO登录回调处理
- 核心职责：
  - 校验state参数与Redis缓存一致性
  - 使用授权码换取access_token
  - 可选：直接RS256验签access_token或调用userinfo接口
  - 匹配/创建本地用户并签发本地HS256 JWT
  - 302重定向到前端页面并附带JWT参数
- 安全要点：
  - state一次性使用与TTL控制
  - client_secret仅在后端使用
  - 严格校验issuer与audience（当启用RS256验签时）

```mermaid
flowchart TD
Start(["回调入口"]) --> CheckState["校验state参数"]
CheckState --> StateOK{"state有效?"}
StateOK --> |否| ErrorState["抛出参数错误异常"]
StateOK --> |是| Exchange["用code换access_token"]
Exchange --> TokenOK{"换取成功?"}
TokenOK --> |否| ErrorToken["抛出网络异常/换取失败"]
TokenOK --> |是| VerifyMode{"启用RS256验签?"}
VerifyMode --> |是| VerifyJWT["RSA公钥验签access_token"]
VerifyMode --> |否| FetchUser["调用userinfo接口"]
VerifyJWT --> ParseUser["解析用户信息"]
FetchUser --> ParseUser
ParseUser --> UpsertUser["匹配/创建本地用户"]
UpsertUser --> IssueLocalJWT["签发本地HS256 JWT"]
IssueLocalJWT --> Redirect["302重定向到前端URL并附带JWT参数"]
Redirect --> End(["结束"])
ErrorState --> End
ErrorToken --> End
```

图表来源
- [SsoLoginBeforeAction.java:1-400](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/action/SsoLoginBeforeAction.java#L1-L400)
- [JwtVerifyService.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/JwtVerifyService.java#L1-L120)

章节来源
- [SsoLoginBeforeAction.java:1-400](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/action/SsoLoginBeforeAction.java#L1-L400)
- [prompt-oauth2-client.md:318-650](file://tscredit-lixiaqu-platform-user/prompt-oauth2-client.md#L318-L650)

### SSO集成配置与RS256验签服务
- 配置项（示例）：
  - sso.client-id、sso.client-secret
  - sso.authorization-uri、sso.token-uri、sso.user-info-uri
  - sso.redirect-uri、sso.state-ttl
  - integration.sso.verify-jwt（启用RS256验签）
  - integration.sso.public-key（RSA公钥）
- RS256验签服务：
  - 使用RSA公钥验证签名
  - 校验exp、nbf、iss、aud等声明
  - 解析Payload为结构化对象
  - 兼容email/eamil字段差异

```mermaid
classDiagram
class IntegrationSsoProperties {
+clientId
+clientSecret
+verifyJwt
+publicKey
+stateTtl
+authorizationUri
+tokenUri
+userInfoUri
+redirectUri
}
class JwtVerifyService {
+verifyAndParse(accessToken) JSONObject
}
IntegrationSsoProperties --> JwtVerifyService : "提供公钥/开关"
```

图表来源
- [IntegrationSsoProperties.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/IntegrationSsoProperties.java#L1-L120)
- [JwtVerifyService.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/JwtVerifyService.java#L1-L120)

章节来源
- [IntegrationSsoProperties.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/IntegrationSsoProperties.java#L1-L120)
- [JwtVerifyService.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/JwtVerifyService.java#L1-L120)
- [application-user.properties:1-200](file://tscredit-lixiaqu-platform-user/src/main/resources/application-user.properties#L1-L200)
- [application-user-dev.properties:1-200](file://tscredit-lixiaqu-platform-user/src/main/resources/application-user-dev.properties#L1-L200)

### 业务模块中的JWT使用
- 权限校验流程：
  - 在各Action中从请求中解析JWT
  - 获取用户标识与角色信息
  - 执行业务逻辑与资源访问控制
- 典型使用点：
  - mj模块：AccessValidatorImpl、BaseAction、EconomicCollectionAction、EconomicReportAction
  - cyl模块：PanoramaAction
  - api模块：AiConversationAction、GoodEntSearchAction

```mermaid
sequenceDiagram
participant Client as "客户端"
participant Action as "业务Action"
participant JWT as "JwtUtil"
participant Service as "业务服务"
Client->>Action : "携带JWT的业务请求"
Action->>JWT : "token(request)"
JWT-->>Action : "返回用户信息"
Action->>Service : "执行业务逻辑"
Service-->>Action : "返回结果"
Action-->>Client : "响应数据"
```

图表来源
- [AccessValidatorImpl.java:1-120](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L1-L120)
- [BaseAction.java:1-200](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/BaseAction.java#L1-L200)
- [EconomicCollectionAction.java:1-220](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/EconomicCollectionAction.java#L1-L220)
- [EconomicReportAction.java:1-220](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/EconomicReportAction.java#L1-L220)
- [PanoramaAction.java:1-300](file://tscredit-lixiaqu-platform-cyl/src/main/java/com/tscredit/cyl/action/PanoramaAction.java#L1-L300)
- [AiConversationAction.java:1-200](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/AiConversationAction.java#L1-L200)
- [GoodEntSearchAction.java:1-140](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/GoodEntSearchAction.java#L1-L140)

章节来源
- [AccessValidatorImpl.java:1-120](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L1-L120)
- [BaseAction.java:1-200](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/BaseAction.java#L1-L200)
- [EconomicCollectionAction.java:1-220](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/EconomicCollectionAction.java#L1-L220)
- [EconomicReportAction.java:1-220](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/action/EconomicReportAction.java#L1-L220)
- [PanoramaAction.java:1-300](file://tscredit-lixiaqu-platform-cyl/src/main/java/com/tscredit/cyl/action/PanoramaAction.java#L1-L300)
- [AiConversationAction.java:1-200](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/AiConversationAction.java#L1-L200)
- [GoodEntSearchAction.java:1-140](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/GoodEntSearchAction.java#L1-L140)

## 依赖关系分析
- 组件耦合：
  - 业务Action依赖JwtUtil进行令牌解析
  - SsoLoginBeforeAction依赖IntegrationSsoProperties与JwtVerifyService（可选）
  - JwtVerifyService依赖IntegrationSsoProperties提供的公钥与开关
- 外部依赖：
  - 上游认证服务（RS256 JWT）
  - Redis（state缓存，TTL控制）
  - 前端页面（302重定向承载JWT参数）

```mermaid
graph LR
ActionMJ["业务Action(mj)"] --> JwtUtil["JwtUtil"]
ActionCY["业务Action(cyl)"] --> JwtUtil
ActionAPI["业务Action(api)"] --> JwtUtil
SsoAction["SsoLoginBeforeAction"] --> JwtUtil
SsoAction --> IntProp["IntegrationSsoProperties"]
SsoAction --> JwtVerify["JwtVerifyService"]
JwtVerify --> IntProp
```

图表来源
- [AccessValidatorImpl.java:1-120](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L1-L120)
- [PanoramaAction.java:1-300](file://tscredit-lixiaqu-platform-cyl/src/main/java/com/tscredit/cyl/action/PanoramaAction.java#L1-L300)
- [AiConversationAction.java:1-200](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/AiConversationAction.java#L1-L200)
- [SsoLoginBeforeAction.java:1-400](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/action/SsoLoginBeforeAction.java#L1-L400)
- [IntegrationSsoProperties.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/IntegrationSsoProperties.java#L1-L120)
- [JwtVerifyService.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/JwtVerifyService.java#L1-L120)

章节来源
- [AccessValidatorImpl.java:1-120](file://tscredit-lixiaqu-platform-mj/src/main/java/com/tscredit/mj/access/AccessValidatorImpl.java#L1-L120)
- [PanoramaAction.java:1-300](file://tscredit-lixiaqu-platform-cyl/src/main/java/com/tscredit/cyl/action/PanoramaAction.java#L1-L300)
- [AiConversationAction.java:1-200](file://tscredit-lixiaqu-platform-api/src/main/java/com/tscredit/api/action/AiConversationAction.java#L1-L200)
- [SsoLoginBeforeAction.java:1-400](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/action/SsoLoginBeforeAction.java#L1-L400)
- [IntegrationSsoProperties.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/IntegrationSsoProperties.java#L1-L120)
- [JwtVerifyService.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/JwtVerifyService.java#L1-L120)

## 性能考虑
- 令牌解析开销：HS256签名验证成本低，适合高并发场景
- 缓存策略：state参数使用Redis缓存并设置TTL，避免重复使用与重放攻击
- 前端重定向：302重定向减少后端渲染压力，提升用户体验
- 验签选择：当启用RS256验签时，减少一次userinfo接口调用，降低延迟

## 故障排除指南
- 常见问题与处理：
  - state校验失败：检查Redis中state是否存在且未过期
  - 授权码换取失败：确认client_id/client_secret正确，上游服务可达
  - RS256验签失败：检查RSA公钥配置与证书有效性
  - 用户信息缺失：手机号/邮箱为空不阻断登录，引导前端首次使用时补全
- 日志与监控：
  - 在回调处理与令牌解析处增加关键日志
  - 监控令牌过期率与刷新频率，评估有效期配置

章节来源
- [prompt-oauth2-client.md:560-650](file://tscredit-lixiaqu-platform-user/prompt-oauth2-client.md#L560-L650)
- [OAuth2对接使用文档.md:396-445](file://tscredit-lixiaqu-platform-user/src/main/resources/docs/OAuth2对接使用文档.md#L396-L445)

## 结论
历下区信用平台采用“上游RS256 + 本地HS256”的双层令牌体系，既满足与上游认证服务的对接，又保证本地接口鉴权的高效与可控。通过严格的state校验、合理的令牌有效期与可选的RS256验签，平台实现了高安全性与良好用户体验的平衡。

## 附录

### JWT配置参数清单
- SSO相关
  - sso.client-id：客户端ID
  - sso.client-secret：客户端密钥（仅后端使用）
  - sso.authorization-uri：授权端点
  - sso.token-uri：令牌端点
  - sso.user-info-uri：用户信息端点
  - sso.redirect-uri：回调重定向地址
  - sso.state-ttl：state缓存TTL（秒）
- 集成SSO可选
  - integration.sso.verify-jwt：是否启用RS256验签
  - integration.sso.public-key：RSA公钥（PEM格式）
- JWT本地相关
  - jwt.secret：HS256密钥（建议与模块常量一致）
  - jwt.expire：本地JWT有效期（秒）

章节来源
- [IntegrationSsoProperties.java:1-120](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/integration/sso/IntegrationSsoProperties.java#L1-L120)
- [application-user.properties:1-200](file://tscredit-lixiaqu-platform-user/src/main/resources/application-user.properties#L1-L200)
- [application-user-dev.properties:1-200](file://tscredit-lixiaqu-platform-user/src/main/resources/application-user-dev.properties#L1-L200)
- [Constant.java:1-25](file://tscredit-lixiaqu-platform-cyl/src/main/java/com/tscredit/cyl/constant/Constant.java#L1-L25)

### 令牌格式说明
- 本地JWT（HS256）：包含用户标识、角色、过期时间等声明，用于内部接口鉴权
- 上游JWT（RS256）：由上游认证服务签发，包含用户标识、权限、aud/iss/nbf/exp等声明，可直接验签或通过userinfo接口获取

章节来源
- [JwtUtil.java:1-200](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/utils/JwtUtil.java#L1-L200)
- [prompt-oauth2-client.md:340-365](file://tscredit-lixiaqu-platform-user/prompt-oauth2-client.md#L340-L365)

### 安全最佳实践
- 严格保护client_secret，仅在后端使用
- state参数必须校验并与IP绑定，设置合理TTL
- 授权码一次性使用，防止重放
- 本地JWT设置合理过期时间，结合刷新策略
- 启用RS256验签时，严格校验iss、aud、exp、nbf等声明
- 前端仅接收并保存JWT，不暴露给后端

章节来源
- [prompt-oauth2-client.md:560-650](file://tscredit-lixiaqu-platform-user/prompt-oauth2-client.md#L560-L650)
- [SsoLoginBeforeAction.java:1-400](file://tscredit-lixiaqu-platform-user/src/main/java/com/tscredit/user/action/SsoLoginBeforeAction.java#L1-L400)