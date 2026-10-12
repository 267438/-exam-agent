"""
自定义课程常量（规格 docs/specs/2026-09-12-custom-learning-plan-design.md）。

集中管理天数钳制、资料上限、通过标准、生成超时等魔法数，
避免这些值散落在 service / prompt / 前端各处而彼此漂移。
"""

# 大纲天数钳制区间
MIN_DAYS = 3
# 未指定天数、由模型自选时的上限（与 custom_course_outline_prompt 的「3~14」一致）
MAX_DAYS = 14
# 用户显式填写「期望天数」时的上限（前端输入框与 custom_course_schema 的 le 与此对齐）
MAX_TARGET_DAYS = 30

# 资料上限
MAX_MATERIALS = 3
MAX_MATERIAL_CHARS = 80_000
MAX_MATERIALS_TOTAL_CHARS = 200_000

# 大纲阶段注入 prompt 的「资料块索引」与「开头节选」预算（字符，二者独立计）
MATERIAL_INDEX_BUDGET = 12_000
MATERIAL_HEAD_EXCERPT = 2_000
# 索引行预览长度；超预算时无标题块压到紧凑值（见 custom_course_material_map）
MATERIAL_PREVIEW_CHARS = 80
MATERIAL_PREVIEW_COMPACT_CHARS = 40
# 讲义阶段注入 prompt 的资料预算（字符）
LESSON_MATERIAL_BUDGET = 6_000

# 小测：固定 3 题，答对 2 题通过（与平台课「满分才过」刻意区分）
QUIZ_TOTAL = 3
# 三题角色，顺序固定。归一化按位置兜底；显式写错才拒绝。产物不保留 role。
QUIZ_ROLES = ("concept", "scenario", "exercise")
PASS_SCORE = 2
# 自定义课小测错题写入错题本时的 module 字面量（与前端筛选项一致）
WRONG_QUESTION_MODULE = "自定义课程"

# 大纲 / 讲义 generating 超时：超过该时长视为崩溃残留，可被接管重试。
# ★ 必须大于一次 LLM 最长耗时（read 120s × (1+重试 1) ≈ 240s）。
# 异步化后 HTTP 不再堵住，轮询期间别人会按这个阈值接管——120 会把还在跑的任务杀掉。
GENERATING_TIMEOUT_SECONDS = 300

# 其它字段约束
TOPIC_MAX_LEN = 200
# 创建时选填的自由文本上限。⚠️ 与 schemas/custom_course_schema.py 里的
# Field(max_length=500) 保持一致（pydantic 无法内联引用本常量）。
DESCRIPTION_MAX_LEN = 500
LEARNER_IDENTITY_MAX_LEN = 500
DEFAULT_DAILY_MINUTES = 45
DEFAULT_LEVEL = "beginner"
LEVELS = ("beginner", "intermediate", "advanced")

# 参与问答检索的块类型（question 用于出题，不入检索）
SEARCHABLE_SECTIONS = ("material", "knowledge", "exercise")

# 课程状态
STATUS_GENERATING = "generating"
STATUS_FAILED = "failed"
STATUS_DRAFT = "draft"
STATUS_ACTIVE = "active"
STATUS_COMPLETED = "completed"

# 讲义状态
LESSON_GENERATING = "generating"
LESSON_READY = "ready"
LESSON_FAILED = "failed"
# 尚未生成讲义（查无讲义行）时的对外状态值。
# ★ 与平台课 day-content 的 not_generated 字面量刻意一致，前端可复用同一套文案。
LESSON_NOT_GENERATED = "not_generated"

# 资料 / 讲义来源模式
SOURCE_LLM = "llm"
SOURCE_MATERIALS = "materials"
