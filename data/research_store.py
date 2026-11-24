"""Local cache for specialist research reports."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Optional

from data.database import connect_database
from schemas.product import Product
from schemas.research import ProductResearchReport, ResearchStatus

RESEARCH_CACHE_TTL = timedelta(days=1)


def _cache_key(product: Product) -> str:
    identity = json.dumps(
        product.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _initialize(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS product_research_cache (
            cache_key TEXT PRIMARY KEY,
            report_json TEXT NOT NULL,
            cached_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )
        """
    )


def get_cached_product_research(
    product: Product,
    now: Optional[datetime] = None,
) -> Optional[ProductResearchReport]:
    """Return a still-valid research report for the exact product identity."""
    current_time = now or datetime.now(timezone.utc)
    with closing(connect_database()) as connection, connection:
        _initialize(connection)
        row = connection.execute(
            """
            SELECT report_json, cached_at, expires_at
            FROM product_research_cache
            WHERE cache_key = ?
            """,
            (_cache_key(product),),
        ).fetchone()
    if row is None:
        return None

    expires_at = datetime.fromisoformat(row["expires_at"])
    if expires_at <= current_time:
        return None
    return ProductResearchReport.model_validate_json(row["report_json"]).model_copy(
        update={
            "cache_hit": True,
            "cached_at": datetime.fromisoformat(row["cached_at"]),
            "cache_expires_at": expires_at,
        }
    )


def cache_product_research(
    product: Product,
    report: ProductResearchReport,
    now: Optional[datetime] = None,
) -> ProductResearchReport:
    """Cache completed source runs briefly; do not cache provider failures."""
    if any(agent.status == ResearchStatus.FAILED for agent in report.agents) or (
        report.zusammenfassung is not None
        and report.zusammenfassung.warnung is not None
    ):
        return report

    cached_at = now or datetime.now(timezone.utc)
    expires_at = cached_at + RESEARCH_CACHE_TTL
    stored_report = report.model_copy(
        update={
            "cache_hit": False,
            "cached_at": None,
            "cache_expires_at": None,
        }
    )
    with closing(connect_database()) as connection, connection:
        _initialize(connection)
        connection.execute(
            """
            INSERT INTO product_research_cache
                (cache_key, report_json, cached_at, expires_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                report_json = excluded.report_json,
                cached_at = excluded.cached_at,
                expires_at = excluded.expires_at
            """,
            (
                _cache_key(product),
                stored_report.model_dump_json(),
                cached_at.isoformat(),
                expires_at.isoformat(),
            ),
        )
    return stored_report.model_copy(
        update={"cached_at": cached_at, "cache_expires_at": expires_at}
    )
