"""
大模型学习「按需生成 Day N+1」的内容结构约束常量。

状态取值与 anchor 构造在模型层（app/models/ai_learning_generated_day.py）,
因为 repository 也要用到它们,而 repository 只依赖 models。

这里只放 **services 侧**才需要的内容结构与超时约束,
避免魔法数散落在 prompt / 校验 / service 各处而彼此漂移
（对齐 services/custom_course_constants.py 的做法）。
"""

# ==================== 超时 ====================

#: 生成超时秒数：超过该时长的 ``generating`` 行视为崩溃残留,可被接管重试。
#:
#: ★ 必须**严格大于一次生成的最长耗时**,否则「还在正常跑」的生成会被
#: 另一次请求当成崩溃残留接管,导致同一天被重复调用 LLM、两次写入互相覆盖。
#:
#: 单次生成最长耗时 = ``llm_service.REQUEST_TIMEOUT.read``（120 秒）
#:                    × (1 + ``custom_course_llm.complete_json`` 的重试次数 1)
#:                  ≈ 240 秒
#: 取 300 秒,留 60 秒网络与解析余量。改动 llm_service 的超时或 complete_json
#: 的重试次数时,**必须同步复核本值**。
#:
#: ⚠️ 前端的轮询放弃阈值与 POST 超时（``DayGenerationPanel`` / ``aiLearningService``）
#: 按本值对齐,不要只改一边。
GENERATING_TIMEOUT_SECONDS = 300

# ==================== 内容结构约束 ====================

#: 知识点恰 3 个（与 Day 1-4 笔记的「今日 3 个知识点」结构一致）
KNOWLEDGE_COUNT = 3

#: 小测恰 3 题（门控判据是「3 题全对才进入下一 Day」）
QUIZ_COUNT = 3

#: 三题角色，顺序固定：概念辨析 / 情景判断 / 针对动手练习的决策题。
#: 归一化按位置兜底；只有显式写错才拒绝。产物本身不保留 role。
QUIZ_ROLES = ("concept", "scenario", "exercise")

#: 选择题选项键恰为 A/B/C/D 四个
QUIZ_OPTION_KEYS = ("A", "B", "C", "D")

#: 复习衔接块 1~2 个
REVIEW_MIN = 1
REVIEW_MAX = 2

#: 知识点正文最小字符数,用于挡住 LLM 返回的空壳内容。
#: 取 200:Day 1-4 的知识点正文均在千字量级,200 只是「明显残缺」的下限。
KNOWLEDGE_MIN_CHARS = 200

#: 正文中禁止出现的字串。
#: 答案只能存在于 quiz 的 answer / explanation 字段,不得混入学习正文,
#: 否则前端渲染学习内容时会直接泄漏答案（沿用 custom_course_validate 的判据）。
FORBIDDEN_ANSWER_MARKERS = ("正确答案",)

#: 知识点允许的子类型锚点（与 ai_learning_parser 的子类型集合一致）
SUB_TYPES = ("concept", "scenario", "interview", "terms", "tool")
