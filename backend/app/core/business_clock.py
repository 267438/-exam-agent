"""Business days/months are Shanghai local; database sessions remain UTC."""

from datetime import datetime, timezone, timedelta

SHANGHAI = timezone(timedelta(hours=8))


def business_today(now: datetime | None = None):
    stamp = now or datetime.now(timezone.utc)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(SHANGHAI).date()
