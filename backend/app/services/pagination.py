"""Offset pagination shared by every list endpoint (R6.3)."""

from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session


def page_of(session: Session, stmt: Select[Any], page: int, page_size: int) -> tuple[list, int]:
    """One page of `stmt`'s rows (pages start at 1) and the total row count."""
    total = session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    rows = session.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    return list(rows), total
