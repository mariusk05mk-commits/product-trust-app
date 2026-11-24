"""Shared SQLite connection setup for local application data."""

import os
import sqlite3
from pathlib import Path


def connect_database() -> sqlite3.Connection:
    """Open the configured application database."""
    path = os.environ.get(
        "PRODUCT_TRUST_DATABASE",
        str(Path(__file__).resolve().parent / "product-trust.sqlite3"),
    )
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection
