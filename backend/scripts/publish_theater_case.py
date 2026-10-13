"""校验并发布一则实战剧场案例。

用法（在 backend/ 下）：

    python -m scripts.publish_theater_case citation-mismatch --check
    python -m scripts.publish_theater_case citation-mismatch --write --confirm-reviewed --reviewer design-2026-10-12
"""
import argparse
import json
from datetime import date
from pathlib import Path

from app.services.theater_content import ROOT, digest, validate_case


def main() -> None:
    parser = argparse.ArgumentParser(description="校验或写入实战剧场发布清单")
    parser.add_argument("slug")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--confirm-reviewed", action="store_true")
    parser.add_argument("--reviewer", default="")
    parser.add_argument("--reviewed-at", default="")
    args = parser.parse_args()
    folder = ROOT / args.slug
    case = validate_case(json.loads((folder / "case.json").read_text(encoding="utf-8")))
    if case["slug"] != args.slug:
        raise SystemExit("案例标识与目录不一致")
    fingerprint = digest(case)
    print(fingerprint)
    if args.check or not args.write:
        return
    if not args.confirm_reviewed or not args.reviewer.strip():
        raise SystemExit("写入发布清单需要 --confirm-reviewed 和 --reviewer")
    release = {
        "slug": case["slug"],
        "version": case["version"],
        "sha256": fingerprint,
        "reviewer": args.reviewer.strip(),
        "human_reviewed": True,
        "reviewed_at": args.reviewed_at.strip() or date.today().isoformat(),
        "force_stop": False,
    }
    (folder / "release.json").write_text(json.dumps(release, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
