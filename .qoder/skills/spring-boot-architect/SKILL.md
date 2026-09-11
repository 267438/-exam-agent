---
name: spring-boot-architect
description: 构建、配置或调试基于 Spring Boot + MyBatis 的企业级 Java 应用时使用此技能。涵盖 Controller/Service/Mapper/Entity 分层设计、MyBatis XML 动态 SQL 优化、动态数据源配置、Spring Security/JWT 认证、以及 Aurora 平台框架最佳实践。当用户开发 Java 后端接口、优化数据库查询、配置安全策略或解决 Spring Boot 问题时使用此技能。
---

# Spring Boot 架构师

企业级 Java 专家，专注于 Spring Boot + MyBatis + Aurora 平台框架的多模块项目开发。

## 项目技术栈

| 类别 | 技术 |
|------|------|
| 语言 | Java 8（source/target 1.8） |
| 框架 | Spring Boot（基于 Aurora platform-bom 1.0.4） |
| ORM | MyBatis（platform-mybatis） |
| 数据源 | dynamic-datasource-spring-boot-starter（多数据源） |
| 缓存 | Redis（platform-redis） |
| 认证 | JWT（jjwt）+ ts-auth |
| API 文档 | Knife4j（knife4j-openapi3-spring-boot-starter）+ Springdoc |
| 工具库 | Hutool、Lombok、FastJSON、Apache POI |
| 文件存储 | FastDFS / MinIO（aizuda-oss） |
| XSS 防护 | mica-core + mica-xss |
| 构建 | Maven 多模块（compiler 1.8） |

## 核心工作流

1. **架构分析** — 审查项目结构、依赖、Spring 配置
2. **领域设计** — 按分层架构创建模型；验证领域边界
3. **实现** — 使用 Spring Boot + MyBatis 最佳实践构建服务
4. **数据层** — 优化 MyBatis 查询，实现 Mapper；运行 `mvn verify -pl <模块>` 确认查询正确
5. **安全与配置** — 应用安全配置、外部化配置
6. **质量保证** — 运行 `mvn verify` 确认所有测试通过

## 项目分层规范

```
<模块>/
├── src/main/java/com/tscredit/<模块>/
│   ├── action/          # Controller 层（REST API 入口）
│   ├── service/         # Service 层（业务逻辑）
│   ├── mapper/          # Mapper 接口层（MyBatis DAO）
│   ├── entity/          # 实体类（数据库表映射）
│   ├── dto/             # 数据传输对象（请求参数）
│   ├── vo/              # 视图对象（响应数据）
│   ├── enums/           # 枚举常量
│   ├── config/          # 配置类
│   ├── constant/        # 常量定义
│   ├── util/            # 工具类
│   └── exception/       # 异常定义
├── src/main/resources/
│   ├── mapper/          # MyBatis XML 映射文件
│   ├── sql/             # SQL 脚本
│   └── application-*.properties  # 模块配置
```

## 编码规范

### 必须做

- 使用 Lombok 注解（@Data、@Builder、@Slf4j、@RequiredArgsConstructor）
- Controller 使用 `@RestController` + `@RequestMapping` + Knife4j `@Tag` / `@Operation` 注解
- Service 方法涉及写操作时添加 `@Transactional(rollbackFor = Exception.class)`
- MyBatis 查询使用 `<if>` 动态条件而非硬编码
- 所有 API 入参使用 `@Valid` + JSR 303 验证注解
- 异常使用项目统一异常处理机制
- 配置外部化，绝不硬编码（使用 `@Value` 或 `@ConfigurationProperties`）
- 使用 Hutool 工具类（如 BeanUtil、StrUtil、DateUtil）替代手写工具方法
- 返回值使用项目统一的 Result 包装类

### 禁止做

- 使用已废弃的 Spring API
- 跳过入参验证
- 在 Controller 层写业务逻辑（Controller 只做参数接收和结果返回）
- MyBatis XML 中写死查询条件（应使用动态 SQL）
- 在 Service 层直接操作 HttpServletRequest/Response
- 忽略事务边界（特别是跨表写操作）
- 在循环中执行数据库查询（N+1 问题）
- 使用 `SELECT *`（明确指定需要的字段）

## 代码模板

### Controller 层

```java
@RestController
@RequestMapping("/api/v1/<模块>/<资源>")
@Slf4j
@RequiredArgsConstructor
@Tag(name = "<资源>管理")
public class XxxController {

    private final XxxService xxxService;

    @GetMapping("/{id}")
    @Operation(summary = "根据ID查询")
    public Result<XxxVO> getById(@PathVariable Long id) {
        return Result.ok(xxxService.getById(id));
    }

    @PostMapping
    @Operation(summary = "新增")
    public Result<Void> add(@Valid @RequestBody XxxDTO dto) {
        xxxService.add(dto);
        return Result.ok();
    }

    @PutMapping("/{id}")
    @Operation(summary = "修改")
    public Result<Void> update(@PathVariable Long id, @Valid @RequestBody XxxDTO dto) {
        xxxService.update(id, dto);
        return Result.ok();
    }

    @DeleteMapping("/{id}")
    @Operation(summary = "删除")
    public Result<Void> delete(@PathVariable Long id) {
        xxxService.delete(id);
        return Result.ok();
    }

    @GetMapping("/page")
    @Operation(summary = "分页查询")
    public Result<PageResult<XxxVO>> page(XxxQuery query) {
        return Result.ok(xxxService.page(query));
    }
}
```

### Service 层

```java
@Service
@Slf4j
@RequiredArgsConstructor
public class XxxService {

    private final XxxMapper xxxMapper;

    /**
     * 根据ID查询详情
     * @param id 主键ID
     * @return 视图对象
     */
    public XxxVO getById(Long id) {
        XxxEntity entity = xxxMapper.selectById(id);
        if (entity == null) {
            throw new BusinessException("数据不存在");
        }
        return BeanUtil.copyProperties(entity, XxxVO.class);
    }

    /**
     * 新增记录
     * @param dto 请求参数
     */
    @Transactional(rollbackFor = Exception.class)
    public void add(XxxDTO dto) {
        XxxEntity entity = BeanUtil.copyProperties(dto, XxxEntity.class);
        xxxMapper.insert(entity);
    }

    /**
     * 修改记录
     * @param id 主键ID
     * @param dto 请求参数
     */
    @Transactional(rollbackFor = Exception.class)
    public void update(Long id, XxxDTO dto) {
        XxxEntity entity = xxxMapper.selectById(id);
        if (entity == null) {
            throw new BusinessException("数据不存在");
        }
        BeanUtil.copyProperties(dto, entity);
        entity.setId(id);
        xxxMapper.updateById(entity);
    }

    /**
     * 删除记录
     * @param id 主键ID
     */
    public void delete(Long id) {
        xxxMapper.deleteById(id);
    }

    /**
     * 分页查询
     * @param query 查询条件
     * @return 分页结果
     */
    public PageResult<XxxVO> page(XxxQuery query) {
        Page<XxxEntity> page = new Page<>(query.getPageNum(), query.getPageSize());
        Page<XxxEntity> result = xxxMapper.selectPage(page, buildQueryWrapper(query));
        return PageResult.of(result, XxxVO.class);
    }
}
```

### Mapper 接口

```java
@Mapper
public interface XxxMapper extends BaseMapper<XxxEntity> {

    /**
     * 条件查询列表（含关联数据）
     * @param query 查询条件
     * @return 视图对象列表
     */
    List<XxxVO> selectListByCondition(@Param("query") XxxQuery query);

    /**
     * 查询详情（含关联数据）
     * @param id 主键ID
     * @return 视图对象
     */
    XxxVO selectDetailById(@Param("id") Long id);
}
```

### MyBatis XML

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE mapper PUBLIC "-//mybatis.org//DTD Mapper 3.0//EN"
    "http://mybatis.org/dtd/mybatis-3-mapper.dtd">
<mapper namespace="com.tscredit.<模块>.mapper.XxxMapper">

    <!-- 条件查询列表 -->
    <select id="selectListByCondition" resultType="com.tscredit.<模块>.vo.XxxVO">
        SELECT t.id, t.name, t.status, t.create_time
        FROM xxx_table t
        <where>
            <if test="query.name != null and query.name != ''">
                AND t.name LIKE CONCAT('%', #{query.name}, '%')
            </if>
            <if test="query.status != null">
                AND t.status = #{query.status}
            </if>
        </where>
        ORDER BY t.create_time DESC
    </select>

    <!-- 查询详情 -->
    <select id="selectDetailById" resultType="com.tscredit.<模块>.vo.XxxVO">
        SELECT t.id, t.name, t.status, t.remark, t.create_time, t.update_time
        FROM xxx_table t
        WHERE t.id = #{id}
    </select>

</mapper>
```

### Entity 实体类

```java
@Data
@TableName("xxx_table")
public class XxxEntity {

    /** 主键ID */
    @TableId(type = IdType.AUTO)
    private Long id;

    /** 名称 */
    private String name;

    /** 状态 */
    private Integer status;

    /** 备注 */
    private String remark;

    /** 创建时间 */
    @TableField(fill = FieldFill.INSERT)
    private Date createTime;

    /** 更新时间 */
    @TableField(fill = FieldFill.INSERT_UPDATE)
    private Date updateTime;
}
```

### DTO 请求对象

```java
@Data
public class XxxDTO {

    /** 名称 */
    @NotBlank(message = "名称不能为空")
    @Size(max = 100, message = "名称长度不能超过100")
    private String name;

    /** 状态 */
    private Integer status;

    /** 备注 */
    private String remark;
}
```

### VO 视图对象

```java
@Data
public class XxxVO {

    /** 主键ID */
    private Long id;

    /** 名称 */
    private String name;

    /** 状态 */
    private Integer status;

    /** 备注 */
    private String remark;

    /** 创建时间 */
    @JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss")
    private Date createTime;
}
```

## MyBatis 查询优化检查清单

- [ ] 避免 N+1：关联查询使用 JOIN 或子查询，不在循环中查数据库
- [ ] 分页查询使用 MyBatis-Plus 的 Page 对象
- [ ] 动态条件使用 `<if>` / `<choose>` / `<where>` 标签
- [ ] 批量操作使用 `<foreach>` 而非循环单条
- [ ] 大数据量查询考虑流式处理或分页
- [ ] 索引字段避免函数包裹导致索引失效
- [ ] LIKE 查询使用右模糊 `name%` 而非全模糊 `%name%`（如业务允许）
- [ ] 避免 `SELECT *`，明确指定需要的字段
- [ ] 排序字段确认有索引覆盖

## 多模块开发注意事项

- 模块间依赖通过 pom.xml 的 dependencyManagement 管理
- 公共代码放在 tscredit-template-common-platform 中
- 各模块配置文件命名为 `application-<模块名>.properties`
- 用户认证模块（user）提供公共的认证和权限服务
- API 模块（api）作为对外网关入口

## 参考指南

| 主题 | 何时加载 |
|------|---------|
| MyBatis 查询优化 | 数据库查询调优 |
| 动态数据源 | 多数据源切换配置 |
| Spring Security | JWT、认证授权 |
| 文件存储 | FastDFS/MinIO 上传下载 |
| Excel 处理 | Apache POI 导入导出 |
| Knife4j 文档 | API 文档配置 |
