"""检查或发布考公小白须知。发布者须逐条核对官方公告，代理不得代填审核人。"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from app.services.exam_guide import GUIDE_DIR, SHANGHAI, digest, validate_guide


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=GUIDE_DIR)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--reviewer")
    parser.add_argument("--confirm-human-review", action="store_true")
    args = parser.parse_args(argv)
    package = json.loads((args.directory / "guide.json").read_text(encoding="utf-8"))
    validate_guide(package)
    print(f"结构校验通过：{len(package['sections'])} 节、{len(package['facts'])} 条事实；不等于人工审核。")
    if not args.publish:
        return 0
    if not args.reviewer or not args.reviewer.strip() or not args.confirm_human_review:
        print("真实审核者填写 --reviewer 并通过 --confirm-human-review 确认已人工核验；代理不得代填。", file=sys.stderr)
        return 2
    path = args.directory / "release.json"
    release = {
        "sha256": digest(package),
        "reviewer": args.reviewer.strip(),
        "human_reviewed": True,
        "reviewed_at": datetime.now(SHANGHAI).isoformat(),
    }
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(release, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)
    print("已写入人工发布清单。内容修改后原哈希会失效，须重新核验。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
