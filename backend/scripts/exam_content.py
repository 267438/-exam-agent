"""检查/发布考公原创包。发布者须逐项核验题干、单位、选项、答案与解析。"""
import argparse
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from app.services.exam_content import CONTENT_DIR, digest, validate_package


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=CONTENT_DIR)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--reviewer")
    parser.add_argument("--confirm-human-review", action="store_true")
    parser.add_argument("--question-ids", nargs="*")
    parser.add_argument("--lesson-ids", nargs="*")
    args = parser.parse_args()
    package = json.loads((args.directory / "content.json").read_text(encoding="utf-8"))
    validate_package(package)
    print(f"算术与结构校验通过：{len(package['questions'])} 题、{len(package['lessons'])} 微课；不等于人工审核。")
    if args.publish:
        if not args.reviewer or not args.reviewer.strip() or not args.confirm_human_review:
            parser.error("真实审核者填写 --reviewer 并通过 --confirm-human-review 确认已人工核验；代理不得代填。")
        path = args.directory / "release.json"
        release = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        for group, id_key, ids in [("questions", "id", args.question_ids), ("lessons", "skill_id", args.lesson_ids)]:
            items = package[group]
            selected = set(ids) if ids is not None else {item[id_key] for item in items}
            if selected - {item[id_key] for item in items}:
                parser.error(f"{group} 包含不存在的标识")
            for item in items:
                if item[id_key] in selected:
                    if item["review_status"] in ("disputed", "retired"):
                        parser.error("有争议或停用内容不得发布")
                    release.setdefault(group, {})[item[id_key]] = {
                        "sha256": digest(item), "reviewer": args.reviewer.strip(), "human_reviewed": True,
                        "reviewed_at": datetime.now(timezone(timedelta(hours=8))).isoformat(),
                    }
        temp = path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(release, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temp.replace(path)
        print("已写入人工发布清单。内容修改后原哈希会失效，须重新核验。")


if __name__ == "__main__":
    main()
