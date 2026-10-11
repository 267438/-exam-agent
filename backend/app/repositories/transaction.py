"""Compose existing repository writes without releasing their transaction locks."""
from contextlib import contextmanager
from sqlalchemy import update
from app.models.user import User


def commit(db):
    if db.info.get("atomic_write"):
        db.flush()
    else:
        db.commit()


@contextmanager
def atomic_write(db, user_id=None):
    nested = db.info.get("atomic_write", False)
    if nested:
        yield
        return
    db.info["atomic_write"] = True
    try:
        if user_id is not None:
            db.execute(update(User).where(User.id == user_id).values(id=User.id))
            db.expire_all()
        yield
        db.flush()
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.info.pop("atomic_write", None)


def serialized_write(function):
    """Serialize user mutations without changing service signatures."""
    from functools import wraps
    from inspect import signature
    arguments = signature(function)

    @wraps(function)
    def wrapped(*args, **kwargs):
        bound = arguments.bind(*args, **kwargs).arguments
        with atomic_write(bound["db"], bound["user_id"]):
            return function(*args, **kwargs)
    return wrapped
