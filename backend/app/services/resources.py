"""Store resources from inventory uploads and live scans (R2.1, R2.5).

Both sources upsert by (provider, account_id, resource_key) and then mark what they did
not see as `gone`. They differ only in scope: an upload replaces its whole account, a scan
only the regions it covered.
"""

from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime
from typing import Literal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.ingest.records import ResourceRecord
from app.models import Resource

Source = Literal["upload", "scan"]


def upsert_resources(
    session: Session,
    provider: str,
    account_id: str,
    records: Iterable[ResourceRecord],
    *,
    source: Source,
    now: datetime,
    ingestion_id: int | None = None,
    scan_id: int | None = None,
) -> set[str]:
    """Insert or update one account's resources. Returns the resource keys seen.

    When a batch repeats a resource, the first record wins.
    """
    existing = {
        r.resource_key: r
        for r in session.scalars(
            select(Resource).where(Resource.provider == provider, Resource.account_id == account_id)
        )
    }
    seen: set[str] = set()
    for record in records:
        if record.resource_key in seen:
            continue
        seen.add(record.resource_key)
        values = asdict(record)
        row = existing.get(record.resource_key)
        if row is None:
            row = Resource(first_seen_at=now, **values)
            session.add(row)
        else:
            for name, value in values.items():
                setattr(row, name, value)
        row.source = source
        row.ingestion_id = ingestion_id
        row.scan_id = scan_id
        row.last_seen_at = now
        row.gone = False
    session.flush()
    return seen


def mark_unseen_gone(
    session: Session,
    provider: str,
    account_id: str,
    seen: set[str],
    *,
    source: Source,
    regions: list[str] | None = None,
) -> None:
    """Mark this source's resources in scope that were not in `seen` as gone.

    Pass `regions` for a scan, which only speaks for the regions it covered.
    """
    conditions = [
        Resource.provider == provider,
        Resource.account_id == account_id,
        Resource.source == source,
        Resource.gone.is_(False),
    ]
    if seen:
        conditions.append(Resource.resource_key.not_in(seen))
    if regions is not None:
        conditions.append(Resource.region.in_(regions))
    session.execute(update(Resource).where(*conditions).values(gone=True))
