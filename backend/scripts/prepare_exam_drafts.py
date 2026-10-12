"""离线准备 AI 辅助原创待审包；不调用模型，不发布，不覆盖已有包。"""
import argparse
import json
from pathlib import Path

SKILLS = [
    {"id": "reading", "title": "读表、单位与时期", "prerequisites": [], "outcome": "识别所求时期、单位与表格对应数据"},
    {"id": "growth", "title": "增长量与增长率", "prerequisites": ["reading"], "outcome": "区分增长量、增长率与百分点"},
    {"id": "base", "title": "现期与基期", "prerequisites": ["growth"], "outcome": "先列倍率关系，再反求基期"},
]
LESSONS = {
    "reading": "# 读表、单位与时期\n\n## 先自检\n1 万等于多少？年份表示时期，万元表示单位。\n\n## 一个方法\n先圈出所求时期、指标、单位，再定位对应行列。题目要元而表中是万元时，需要乘 10000。\n\n## 例题\n虚构社区服务表：2024 年 120 人次，2025 年 180 人次。问 2024 年服务量，直接定位 120；不要拿最近年份代替所求时期。\n\n## 错误对照\n把“增加多少”当作“今年多少”、把万元当元，都会改变所求量。\n\n## 总结\n用一句话说明你先圈了哪三个信息。之后独立做未见题；看过例题不算新题迁移。",
    "growth": "# 增长量与增长率\n\n## 先自检\n20% 等于 0.2。100 到 120，增加量为 20。\n\n## 一个概念\n基期 B 是原来的规模；现期 C 是比较后的规模。增长量=C−B，有原数量单位；增长率=(C−B)/B，没有原数量单位。B 必须大于 0。\n\n## 例题\n虚构甲站去年 240 人次，今年 300 人次。增长量 60 人次；增长率 60÷240=25%。60÷300 算的是增加量占今年的比重。\n\n## 错误对照\n覆盖率从 20% 到 25%，增加 5 个百分点，相对增长 25%；不能把两个量混用。\n\n## 总结\n增长率为什么以原来规模为分母？先自己解释，再做独立练习。",
    "base": "# 现期与基期\n\n## 先自检\n增长 20% 后的倍率为 1.2；减少 20% 后为 0.8。\n\n## 一个方法\n现期=基期×(1+增长率)，所以基期=现期÷(1+增长率)。先判断题目给的是哪个时期，再列式。\n\n## 例题\n虚构乙站今年 360 人次，比去年增长 20%。360=去年×1.2，去年=300 人次。减少时把增长率作为负数：今年 960，比去年减少 20%，去年=960÷0.8=1200。\n\n## 错误对照\n360−360×20% 用错了增幅对应的基准。比较起点为 0 时不能套普通增长率公式。\n\n## 总结\n为什么反求去年使用除法？看过例题之后，换题面独立验证，隔天再检验。",
}


def make_question(skill, index, purpose):
    n = index + 1
    variant = index % 4
    unit = "件"
    if skill == "reading":
        a, b = 110 + n * 10, 180 + n * 20
        if variant == 0:
            stem = f"虚构项目服务表：2024年{a}件，2025年{b}件。2024年完成多少件？"
            expected, formula, values, suffix = a, "identity", [a], "件"
        elif variant == 1:
            stem = f"虚构项目金额表（单位：万元）：甲项目{n + 2}，乙项目{n + 5}。甲项目金额相当于多少元？"
            expected, formula, values, suffix = (n + 2) * 10000, "multiply", [n + 2, 10000], "元"
        elif variant == 2:
            stem = f"虚构场馆来访量：2024年{a}人次，2025年{b}人次。2025年比2024年增加多少人次？"
            expected, formula, values, suffix = b - a, "subtract", [b, a], "人次"
        else:
            stem = f"虚构社区活动表：甲社区{a}场，乙社区{b}场。两个社区合计开展多少场？"
            expected, formula, values, suffix = a + b, "add", [a, b], "场"
        hints = ["先圈出题目问的时期、指标、单位。", "定位对应行列，检查是否需要换算或求和。"]
    elif skill == "growth":
        a, rate = 200 + n * 100, [10, 20, 25, 50][variant]
        b = a * (100 + rate) // 100
        if variant in (0, 1):
            stem = f"虚构项目去年完成{a}件，今年完成{b}件。同比增长率是多少？"
            expected, formula, values, suffix = rate, "growth_rate", [a, b], "%"
        elif variant == 2:
            stem = f"虚构项目去年完成{a}件，今年完成{b}件。今年增长量是多少件？"
            expected, formula, values, suffix = b - a, "subtract", [b, a], "件"
        else:
            stem = f"虚构项目覆盖率从{n + 10}%升至{n + 17}%。提高了多少个百分点？"
            expected, formula, values, suffix = 7, "subtract", [n + 17, n + 10], "个百分点"
        hints = ["题目问的是增长量、增长率，还是百分点？", "增长率的分母应取比较起点；百分点直接求百分数之差。"]
    else:
        a, rate = 400 + n * 100, [10, 20, 25, -20][variant]
        b = a * (100 + rate) // 100
        direction = f"增长{rate}%" if rate > 0 else f"减少{-rate}%"
        stem = f"虚构项目今年完成{b}件，比去年{direction}。去年完成多少件？"
        expected, formula, values, suffix = a, "base", [b, rate], "件"
        hints = ["先判断题目给的是今年还是去年。", "用现期=基期×倍率列式，减少时倍率小于1。"]
    offsets = [0, 11 + n, 29 + n, -(7 + n)]
    answers = [expected + offset for offset in offsets]
    rotate = index % 4
    answers = answers[rotate:] + answers[:rotate]
    options = [{"key": key, "text": f"{value}{suffix}", "value": str(value)}
               for key, value in zip("ABCD", answers)]
    answer = next(opt["key"] for opt in options if opt["value"] == str(expected))
    return {
        "id": f"{skill}-{n:02d}", "version": "1", "family_id": f"{skill}-method-{variant}",
        "skill_id": skill, "purpose": purpose, "difficulty": "基础", "estimated_minutes": 4,
        "stem": stem, "options": options, "answer": answer,
        "analysis": f"先定位比较时期和单位。独立算术依据：{formula}({', '.join(map(str, values))}) = {expected}{suffix}。答案为 {answer}。",
        "hints": hints, "arithmetic": {"operation": formula, "values": list(map(str, values))},
        "source": {"type": "ai_assisted_original", "label": "AI辅助原创 · 虚构数据 · 非真题", "created_at": "2026-10-09"},
        "review_status": "pending_review", "transfer_type": "near",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[2] / "docs/public-courses/henan-data-foundations/content.json")
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit("内容包已存在，拒绝覆盖；修改时需要新版本并重新人工审核。")
    purposes = ["diagnostic"] * 4 + ["practice"] * 6 + ["review"] * 4 + ["weekly_check"] * 4 + ["reserve"] * 2
    package = {"version": "1", "title": "河南省考 · 资料分析专项（试用）", "skills": SKILLS,
               "lessons": [{"skill_id": skill["id"], "version": "1", "markdown": LESSONS[skill["id"]], "review_status": "pending_review"} for skill in SKILLS],
               "questions": [make_question(skill["id"], i, purpose) for skill in SKILLS for i, purpose in enumerate(purposes)]}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(package, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("已写入3节微课、60道待审题；没有发布任何内容。")


if __name__ == "__main__":
    main()
