"""SQLite persistence for assessment audit records and source checks."""

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import List

from data.database import connect_database
from schemas.governance import ReviewQueueItem, SourceVerificationReport
from schemas.product import SourceReference


def _initialize(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS assessment_runs (
            run_id TEXT PRIMARY KEY,
            product_id TEXT NOT NULL,
            input_json TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS review_queue (
            review_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES assessment_runs(run_id),
            product_id TEXT NOT NULL,
            reasons_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS review_queue_status_created
            ON review_queue(status, created_at);
        CREATE TABLE IF NOT EXISTS source_verification_events (
            event_id TEXT PRIMARY KEY,
            source_key TEXT NOT NULL,
            source_json TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )


def record_assessment_run(
    product_id: str,
    input_json: str,
    result_json: str,
    needs_human_review: bool,
    review_reasons: List[str],
) -> str:
    """Persist an immutable assessment result and enqueue flagged cases."""
    run_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()
    with closing(connect_database()) as connection, connection:
        _initialize(connection)
        connection.execute(
            """
            INSERT INTO assessment_runs
                (run_id, product_id, input_json, result_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (run_id, product_id, input_json, result_json, created_at),
        )
        if needs_human_review:
            connection.execute(
                """
                INSERT INTO review_queue
                    (review_id, run_id, product_id, reasons_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    str(uuid.uuid4()),
                    run_id,
                    product_id,
                    json.dumps(review_reasons),
                    created_at,
                ),
            )
    return run_id


def record_source_verification(
    source: SourceReference,
    report: SourceVerificationReport,
) -> None:
    """Append a source verification event without overwriting prior checks."""
    source_key = "|".join(
        (str(source.url), source.publisher.lower(), source.source_type.value)
    )
    with closing(connect_database()) as connection, connection:
        _initialize(connection)
        connection.execute(
            """
            INSERT INTO source_verification_events
                (event_id, source_key, source_json, result_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                source_key,
                source.model_dump_json(),
                report.model_dump_json(),
                report.checked_at.isoformat(),
            ),
        )


def get_open_review_queue() -> List[ReviewQueueItem]:
    """Return queued review cases in creation order."""
    with closing(connect_database()) as connection:
        _initialize(connection)
        rows = connection.execute(
            """
            SELECT review_id, product_id, reasons_json, status, created_at
            FROM review_queue
            WHERE status = 'open'
            ORDER BY created_at, review_id
            """
        ).fetchall()
    return [
        ReviewQueueItem(
            review_id=row["review_id"],
            product_id=row["product_id"],
            reasons=json.loads(row["reasons_json"]),
            status=row["status"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )
        for row in rows
    ]
