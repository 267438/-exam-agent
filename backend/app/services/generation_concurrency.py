"""Short generation transactions. Tokens never leave service/background boundaries."""
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import update


def pure_data(row):
    return SimpleNamespace(**{
        column.key: deepcopy(getattr(row, column.key))
        for column in row.__table__.columns
    })


def release(db):
    """No attached ORM instance may reopen a transaction during model waiting."""
    # Materialize scalar state before detach; callers may retain IDs, never lazy-load.
    for row in list(db.identity_map.values()):
        pure_data(row)
    db.expunge_all()
    db.close()


def start_batch(db, row, values, *, expected_status=None, expected_version=None):
    """CAS observed state and version; caller commits the short transaction."""
    model = type(row)
    version = row.generation_version if expected_version is None else expected_version
    status = row.status if expected_status is None else expected_status
    predicates = [model.id == row.id, model.user_id == row.user_id,
                  model.status == status, model.generation_version == version]
    if status != "generating":
        predicates.append(model.execution_token.is_(None))
    result = db.execute(update(model).where(*predicates).values(**values, generation_version=version + 1, execution_token=None),
        execution_options={"synchronize_session": False})
    if result.rowcount != 1:
        db.rollback()
        return None
    db.expire_all()
    return version + 1


def claim_executor(db, row, version, status="generating"):
    """Only one executor can pay for a specific persisted batch."""
    model = type(row)
    token = str(uuid4())
    result = db.execute(update(model).where(
        model.id == row.id, model.user_id == row.user_id,
        model.status == status, model.generation_version == version,
        model.execution_token.is_(None),
    ).values(execution_token=token), execution_options={"synchronize_session": False})
    db.commit()
    return token if result.rowcount == 1 else None


def lock_result(db, model, row_id, user_id, version, token, status="generating"):
    """Lock and validate before any result, chunks, progress, or review write."""
    return db.query(model).filter(
        model.id == row_id, model.user_id == user_id,
        model.status == status, model.generation_version == version,
        model.execution_token == token,
    ).populate_existing().with_for_update().one_or_none()


def fail_unclaimed_batch(db, model, user_id, version, predicates, values):
    """Fail the exact unpaid batch without disturbing a claimed/newer executor."""
    result = db.execute(update(model).where(
        model.user_id == user_id, model.status == "generating",
        model.generation_version == version, model.execution_token.is_(None), *predicates,
    ).values(status="failed", error_message="额度不足，请调整额度后重试", **values),
        execution_options={"synchronize_session": False})
    db.commit()
    return result.rowcount == 1
