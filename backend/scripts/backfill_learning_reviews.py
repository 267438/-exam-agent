"""幂等补建已交卷公开课的缺失复习卡；不改已有调度或任何成绩。"""

import argparse
from app.core.business_clock import business_today
from datetime import date, timedelta

from app.core.database import SessionLocal
from app.models.ai_learning import AiLearningProgress
from app.repositories.ai_learning_repository import AiLearningRepository


def backfill(db, dry_run: bool) -> int:
    from app.core.sqlite_maintenance import require_sqlite

    require_sqlite(db.get_bind())
    db.get_bind().echo = False  # 运维输出仅保留计数，不打印用户数据 SQL。
    repo = AiLearningRepository(db)
    missing = []
    rows = db.query(AiLearningProgress).filter(AiLearningProgress.quiz_taken.is_(True)).all()
    for row in rows:
        for card in repo.list_lesson_chunks(row.day, row.user_id, course_slug=row.course_slug):
            if card.section_type not in ("knowledge", "review") or (card.anchor or "").startswith("user:"):
                continue
            if repo.get_review(card.id, user_id=row.user_id) is None:
                missing.append((row.user_id, card.id, bool(card.is_weak)))
    if not dry_run:
        due = (business_today() + timedelta(days=1)).isoformat()
        for uid, chunk_id, weak in missing:
            repo.ensure_review(uid, chunk_id, due, is_weak=weak)
        db.commit()
    return len(missing)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        count = backfill(db, args.dry_run)
    print(f"{'DRY-RUN' if args.dry_run else 'OK'}: missing_reviews={count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
