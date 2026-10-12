"""在测试副本中还原缺公共讲义的场景；不依赖本机发布到了哪天。"""

from app.models.ai_learning import AiLearningChunk, AiLearningReview, PUBLIC_OWNER


def remove_public_days(db, days):
    ids = db.query(AiLearningChunk.id).filter(
        AiLearningChunk.owner_user_id == PUBLIC_OWNER,
        AiLearningChunk.course_slug == "agent-learning",
        AiLearningChunk.day.in_(list(days)),
    )
    db.query(AiLearningReview).filter(AiLearningReview.chunk_id.in_(ids)).delete(
        synchronize_session=False,
    )
    db.query(AiLearningChunk).filter(AiLearningChunk.id.in_(ids)).delete(
        synchronize_session=False,
    )
    db.commit()
    db.expunge_all()
