"""
大模型学习笔记解析器：把 docs/ai-learning/*.md 解析为结构化 chunk 与进度记录。

设计要点（对齐实施方案第五节）：
- 纯函数，不做 IO，便于单元测试
- 章节定位一律按标题关键词，不按序号（Day 3 是七节文档，序号会漂移）
- 标题扫描必须跳过代码围栏内的内容（题目里内嵌 ```java 代码块，其中含 `while (true)` 等，
  且代码块内可能出现形如 `###` 的行）
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ==================== 正则定义 ====================

# 文档标题：按课配置。agent-learning 兼容「学习路线」后缀（不改已发布 Day 文件）。
DEFAULT_TITLE_PATTERN = r"大模型\s*Agent\s*学习(?:路线)?"


def day_heading_re(title_pattern: str | None = None) -> re.Pattern[str]:
    """按课程名生成一级标题正则，捕获天数。"""
    pat = title_pattern or DEFAULT_TITLE_PATTERN
    return re.compile(rf"^#\s*(?:{pat})\s*[—\-–]\s*第\s*(\d+)\s*天")


DAY_HEADING = day_heading_re()

H2 = re.compile(r"^##\s+(.+?)\s*$")
H3 = re.compile(r"^###\s+(.+?)\s*$")
H4 = re.compile(r"^####\s+(.+?)\s*$")
FENCE = re.compile(r"^\s*```")

# 知识点 / 复习 标题归一化匹配（去空格、全角冒号转半角后）
KP_TITLE = re.compile(r"^知识点\s*(\d+)\s*[:：]\s*(.+)$")
RV_TITLE = re.compile(r"^复习\s*(\d+)\s*[:：]\s*(.+)$")
Q_TITLE = re.compile(r"^题目\s*(\d+)\s*$")
# 练习小节实际标题为「练习目标：xxx」（并非「动手练习」）
EX_TITLE = re.compile(r"练习目标|动手练习")
# 复习类内容的其他形态，如 Day 4 的「Day 3 速查卡（30 秒自检，遗忘风险中）」
RV_ALT = re.compile(r"速查卡|自检")
# 完整 25 天路线表所在的三级标题「完整学习路线（25 天）」
ROUTE_TITLE = re.compile(r"学习路线")

# 进度记录代码块
PROGRESS_BLOCK = re.compile(r"```[^\n]*\n(【学习进度记录】.*?)```", re.S)
FIELD = re.compile(r"^(当前天数|今日日期|学习主题|掌握状态|间隔说明)\s*[:：]\s*(.*)$")

# 选择题选项行： A. xxx / A、xxx
OPTION = re.compile(r"^([A-D])\s*[.、．)]\s*(.+)$")

# 复选框列表项
CHECK_ITEM = re.compile(r"^\s*-\s*\[([xX ])\]\s*(.+)$")

# java 代码块
JAVA_FENCE = re.compile(r"```java\s*\n(.*?)```", re.S)

# 教练日志：Day N 小测成绩：2.5/3
LOG_SCORE = re.compile(r"Day\s*(\d+)\s*小测成绩\s*[:：]\s*([\d.]+)\s*/\s*(\d+)")
LOG_GAP = re.compile(r"距上次学习[（(]?[^）)]*[）)]?\s*隔\s*(\d+)\s*天")
LOG_QUIZ_SKIPPED = re.compile(r"Day\s*(\d+)\s*小测未作答")
LOG_NO_ADVANCE = re.compile(r"之后\s*再开启\s*Day\s*(\d+)")

# ==================== 章节关键词 ====================

SEC_KNOWLEDGE = "知识点"
SEC_REVIEW = "间隔复习"
SEC_QUIZ = "小测验"
SEC_STRATEGY = "学习策略说明"
SEC_PROGRESS = "学习进度记录"

# 知识点内部的四级标题子类型
SUB_TYPE_MAP = (
    ("概念解释", "concept"),
    ("关键术语", "terms"),
    ("应用场景", "scenario"),
    ("常见面试题", "interview"),
    ("面试题", "interview"),
    ("动手练习", "tool"),
)

# ==================== 标签词表 ====================

TAG_KEYWORDS = (
    "Token", "上下文窗口", "temperature", "top_p", "Prompt", "Few-shot", "Zero-shot",
    "Chain-of-Thought", "CoT", "Agent", "ToolRegistry", "Function Calling", "MCP",
    "Embedding", "向量", "余弦相似度", "HNSW", "IVF", "RAG", "Chunking", "Rerank",
    "检索", "记忆", "ReAct", "Plan-and-Execute", "Reflexion", "多 Agent", "A2A",
    "评估", "部署", "流式", "重试", "熔断", "限流", "向量数据库", "语义",
    "装箱", "拆箱", "擦除", "通配符", "PECS", "serialVersionUID", "BigDecimal",
    "值传递", "hashCode", "StringBuilder", "反射", "动态代理",
)


@dataclass
class Chunk:
    """解析出的一个知识卡。"""

    day: int
    section_type: str
    anchor: str
    seq: int = 0
    sub_types: list[str] = field(default_factory=list)
    title: str = ""
    content: str = ""
    options: list[dict] = field(default_factory=list)
    java_code: str = ""
    tags: list[str] = field(default_factory=list)
    is_weak: bool = False
    source_file: str = ""

    @property
    def char_count(self) -> int:
        return len(self.content)


@dataclass
class Progress:
    """解析出的一天学习进度。"""

    day: int
    study_date: str = ""
    topic: str = ""
    mastery_status: str = "待评估"
    interval_note: str = ""
    learned_points: list[str] = field(default_factory=list)
    pending_route: list[str] = field(default_factory=list)
    weak_points: list[str] = field(default_factory=list)
    quiz_score: float | None = None
    quiz_total: int | None = None
    quiz_taken: bool = False
    source_file: str = ""


@dataclass
class ParsedDoc:
    """一个 Markdown 文件的解析结果。"""

    source_file: str
    day: int
    chunks: list[Chunk] = field(default_factory=list)
    progress: Progress | None = None
    # 教练日志中提取的额外进度信息：{day: {quiz_score, quiz_total, quiz_taken, interval_note}}
    log_hints: dict[int, dict] = field(default_factory=dict)
    # 学习者约定的节奏门控（不要提前推进）
    no_advance_after_day: int | None = None


# ==================== 工具函数 ====================


def _normalize_heading(text: str) -> str:
    """归一化标题：去首尾空格、去内部空格、全角冒号转半角。"""
    return re.sub(r"\s+", "", text.strip()).replace("：", ":")


def heading_offsets(lines: list[str]) -> list[tuple[int, int, str]]:
    """
    扫描出所有标题行，返回 [(行号, 级别, 文本)]。

    必须跳过代码围栏内的行，否则题目内嵌的 java 代码块会破坏切分。
    """
    result: list[tuple[int, int, str]] = []
    in_fence = False
    for idx, line in enumerate(lines):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line.startswith("#### "):
            result.append((idx, 4, line[5:].strip()))
        elif line.startswith("### "):
            result.append((idx, 3, line[4:].strip()))
        elif line.startswith("## "):
            result.append((idx, 2, line[3:].strip()))
        elif line.startswith("# "):
            result.append((idx, 1, line[2:].strip()))
    return result


def _section_slices(
    lines: list[str], level: int, keyword: str
) -> list[tuple[int, int, str]]:
    """
    按「指定级别标题 + 关键词」切出章节区间。

    Returns:
        [(标题行号, 结束行号(不含), 标题文本)]
    """
    heads = heading_offsets(lines)
    out: list[tuple[int, int, str]] = []
    for i, (ln, lv, text) in enumerate(heads):
        if lv != level or keyword not in text:
            continue
        # 结束位置：下一个级别 <= level 的标题
        end = len(lines)
        for next_ln, next_lv, _ in heads[i + 1:]:
            if next_lv <= level:
                end = next_ln
                break
        out.append((ln, end, text))
    return out


def _sub_slices(lines: list[str], start: int, end: int) -> list[tuple[int, int, str]]:
    """在 [start, end) 区间内按四级标题切子段。保持代码围栏感知。"""
    heads = [h for h in heading_offsets(lines) if start <= h[0] < end and h[1] == 4]
    out: list[tuple[int, int, str]] = []
    for i, (ln, _lv, text) in enumerate(heads):
        nxt = heads[i + 1][0] if i + 1 < len(heads) else end
        out.append((ln, nxt, text))
    return out


def _join(lines: list[str], start: int, end: int) -> str:
    """拼接区间文本并清理首尾空白与分隔线。"""
    text = "\n".join(lines[start:end]).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip("-\n ").strip()


def _extract_sub_types(content: str) -> list[str]:
    """
    抽取块内包含的全部子类型锚点，按出现顺序去重。

    一个知识点块同时含「概念解释 / Java 工程中的应用场景 / 常见面试题」三段，
    因此 sub_type 不应是单值。检索时取其中最贴合提问形态的锚点参与加权
    （见实施方案 5.3），这样既不必把知识点拆碎，又保留了结构先验。
    """
    found: list[str] = []
    for line in content.splitlines():
        m = H4.match(line)
        if not m:
            continue
        heading = m.group(1)
        for kw, sub in SUB_TYPE_MAP:
            if kw in heading and sub not in found:
                found.append(sub)
                break
    return found


def _extract_tags(text: str) -> list[str]:
    """按词表抽取标签，保持词表顺序，去重。"""
    tags: list[str] = []
    for kw in TAG_KEYWORDS:
        if kw in text and kw not in tags:
            tags.append(kw)
    return tags


def _extract_options(content: str) -> list[dict]:
    """抽取选择题选项，同时支持带 markdown 行尾双空格的写法。"""
    options: list[dict] = []
    in_fence = False
    for line in content.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = OPTION.match(line.strip())
        if m:
            options.append({"key": m.group(1), "text": m.group(2).strip().rstrip("  ")})
    return options


def _extract_java(content: str) -> str:
    """抽取所有 java 代码块。"""
    blocks = JAVA_FENCE.findall(content)
    return "\n\n".join(b.strip() for b in blocks).strip()


# ==================== 主解析入口 ====================


def parse_markdown(
    text: str,
    source_file: str = "",
    *,
    title_pattern: str | None = None,
    allow_coach_log: bool = True,
) -> ParsedDoc:
    """
    解析单个 Markdown 文件。

    Args:
        text: 文件全文
        source_file: 文件名（写入 chunk.source_file）
        title_pattern: 一级标题课程名正则；缺省兼容「大模型 Agent 学习(路线)?」
        allow_coach_log: 非 Day 文件是否按教练日志解析（仅 agent-learning）
    """
    lines = text.splitlines()

    heading = day_heading_re(title_pattern)
    day_match = heading.search(text)
    if day_match:
        day = int(day_match.group(day_match.lastindex or 1))
        doc = _parse_day_doc(lines, day, source_file)
    else:
        doc = ParsedDoc(source_file=source_file, day=0)
        if allow_coach_log:
            doc.log_hints = _parse_log(lines)
            m = LOG_NO_ADVANCE.search(text)
            if m:
                doc.no_advance_after_day = int(m.group(1)) - 1

    if doc.progress and doc.no_advance_after_day is None:
        doc.no_advance_after_day = doc.day

    return doc


def _parse_day_doc(lines: list[str], day: int, source_file: str) -> ParsedDoc:
    """解析 Day 文档。"""
    doc = ParsedDoc(source_file=source_file, day=day)

    # ---- 1. 三级标题块：知识点 / 间隔复习 / 小测题目 / 动手练习 ----
    h3_all = [h for h in heading_offsets(lines) if h[1] == 3]
    seq = 0
    weak_titles = _weak_titles(lines)
    for i, (ln, _lv, text) in enumerate(h3_all):
        end = h3_all[i + 1][0] if i + 1 < len(h3_all) else len(lines)
        norm = _normalize_heading(text)

        # --- 知识点 ---
        m_kp = KP_TITLE.match(norm)
        if m_kp:
            seq += 1
            num = int(m_kp.group(1))
            content = _join(lines, ln + 1, end)
            chunk = Chunk(
                day=day,
                section_type="knowledge",
                anchor=f"day{day:02d}:knowledge:{num}",
                seq=seq,
                title=text,
                content=content,
                java_code=_extract_java(content),
                sub_types=_extract_sub_types(content),
                tags=_extract_tags(text + content),
                is_weak=any(t and t in content for t in weak_titles),
                source_file=source_file,
            )
            doc.chunks.append(chunk)
            continue

        # --- 间隔复习项（「复习 N：」或「Day N 速查卡」）---
        m_rv = RV_TITLE.match(norm)
        if m_rv or RV_ALT.search(norm):
            seq += 1
            anchor_key = str(int(m_rv.group(1))) if m_rv else "checkcard"
            content = _join(lines, ln + 1, end)
            chunk = Chunk(
                day=day,
                section_type="review",
                anchor=f"day{day:02d}:review:{anchor_key}",
                seq=seq,
                title=text,
                content=content,
                java_code=_extract_java(content),
                sub_types=_extract_sub_types(content),
                tags=_extract_tags(text + content),
                # 复习项本身就是教练判定的高遗忘风险点
                is_weak=True,
                source_file=source_file,
            )
            doc.chunks.append(chunk)
            continue

        # --- 小测题目 ---
        m_q = Q_TITLE.match(norm)
        if m_q:
            seq += 1
            num = int(m_q.group(1))
            content = _join(lines, ln + 1, end)
            doc.chunks.append(
                Chunk(
                    day=day,
                    section_type="question",
                    anchor=f"day{day:02d}:question:{num}",
                    seq=seq,
                    title=text,
                    content=content,
                    options=_extract_options(content),
                    java_code=_extract_java(content),
                    tags=_extract_tags(content),
                    source_file=source_file,
                )
            )
            continue

        # --- 动手练习（标题为「练习目标：xxx」）---
        if EX_TITLE.search(text):
            seq += 1
            content = _join(lines, ln + 1, end)
            doc.chunks.append(
                Chunk(
                    day=day,
                    section_type="exercise",
                    anchor=f"day{day:02d}:exercise:1",
                    seq=seq,
                    title=text,
                    content=content,
                    java_code=_extract_java(content),
                    sub_types=["tool"],
                    tags=_extract_tags(text + content),
                    source_file=source_file,
                )
            )
            continue

        # --- 完整 25 天路线表（Day 1 的三级标题「完整学习路线（25 天）」）---
        if ROUTE_TITLE.search(text):
            seq += 1
            content = _join(lines, ln + 1, end)
            doc.chunks.append(
                Chunk(
                    day=day,
                    section_type="route",
                    anchor=f"day{day:02d}:route:1",
                    seq=seq,
                    title=text,
                    content=content,
                    source_file=source_file,
                )
            )

    # ---- 2. 学习策略说明（二级章节整节）----
    for ln, end, text in _section_slices(lines, 2, SEC_STRATEGY):
        doc.chunks.append(
            Chunk(
                day=day,
                section_type="strategy",
                anchor=f"day{day:02d}:strategy:1",
                seq=900,
                title=text,
                content=_join(lines, ln + 1, end),
                source_file=source_file,
            )
        )

    # ---- 3. 进度记录 ----
    doc.progress = _parse_progress_block(lines, day, source_file)

    return doc


def _weak_titles(lines: list[str]) -> list[str]:
    """提取「薄弱点记录」里的关键词，用于标记相关知识点为薄弱。"""
    text = "\n".join(lines)
    m = re.search(r"薄弱点记录\s*[:：]\s*\n(.*?)(?:\n\s*待学路线|\Z)", text, re.S)
    if not m:
        return []
    titles: list[str] = []
    for item in m.group(1).splitlines():
        item = item.strip()
        if not item.startswith("-"):
            continue
        titles.append(item.lstrip("- ").strip())
    return titles


def _parse_progress_block(lines: list[str], day: int, source_file: str) -> Progress | None:
    """解析 ```【学习进度记录】``` 代码块。"""
    text = "\n".join(lines)
    m = PROGRESS_BLOCK.search(text)
    if not m:
        return None

    body = m.group(1)
    progress = Progress(day=day, source_file=source_file)

    # 单值字段
    for line in body.splitlines():
        fm = FIELD.match(line.strip())
        if not fm:
            continue
        key, value = fm.group(1), fm.group(2).strip()
        if key == "今日日期":
            progress.study_date = value
        elif key == "学习主题":
            progress.topic = value
        elif key == "掌握状态":
            progress.mastery_status = value
        elif key == "间隔说明":
            progress.interval_note = value

    # 列表字段：已学知识点 / 待学路线 / 薄弱点记录
    mode = ""
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("已学知识点"):
            mode = "learned"
            continue
        if stripped.startswith("待学路线"):
            mode = "route"
            continue
        if stripped.startswith("薄弱点记录"):
            mode = "weak"
            continue
        cm = CHECK_ITEM.match(stripped)
        if cm:
            checked, item = cm.group(1).lower() == "x", cm.group(2).strip()
            if mode == "learned" and checked:
                progress.learned_points.append(item)
            elif mode == "route" and not checked:
                progress.pending_route.append(item)
            continue
        if mode == "weak" and stripped.startswith("-"):
            progress.weak_points.append(stripped.lstrip("- ").strip())

    return progress


def _parse_log(lines: list[str]) -> dict[int, dict]:
    """解析教练日志，提取每日小测成绩等信息。"""
    text = "\n".join(lines)
    hints: dict[int, dict] = {}

    def _slot(day: int) -> dict:
        return hints.setdefault(day, {})

    for m in LOG_SCORE.finditer(text):
        day, score, total = int(m.group(1)), float(m.group(2)), int(m.group(3))
        slot = _slot(day)
        slot["quiz_score"] = score
        slot["quiz_total"] = total
        slot["quiz_taken"] = True

    for m in LOG_GAP.finditer(text):
        # 日志里「距上次学习隔24天」紧邻该 Day 的段落，按已出现的最近一个 Day 归属
        prefix = text[: m.start()]
        day_hits = re.findall(r"—\s*Day\s*(\d+)", prefix)
        if day_hits:
            _slot(int(day_hits[-1])).setdefault(
                "interval_note", f"距上次学习隔 {m.group(1)} 天"
            )

    for m in LOG_QUIZ_SKIPPED.finditer(text):
        day = int(m.group(1))
        _slot(day)["quiz_taken"] = False

    return hints
