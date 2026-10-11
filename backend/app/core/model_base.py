"""Pure model metadata; importing models never reads configuration or opens a database."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
