"""Tiny SQLite fixture that stands in for an authorized PAN registry."""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "mock_pan_registry.sqlite3"

# Deliberately fictional values used only to demonstrate a local database match.
SEED_RECORD = ("ABCPM1234D", "SAMPLE MEHTA", "1990-01-15")
GST_SEED_RECORD = (
    "27ABCDE1234F1Z0",
    "SAMPLE MEHTA TRADERS",
    "SAMPLE MEHTA TRADERS",
    "Active",
    "27",
    "2020-01-15",
)


def _select_record(connection: sqlite3.Connection, pan_number: str) -> dict[str, str] | None:
    connection.row_factory = sqlite3.Row
    row = connection.execute(
        """SELECT pan_number, holder_name, date_of_birth_or_incorporation
           FROM pan_registry WHERE pan_number = ?""",
        (pan_number,),
    ).fetchone()
    return dict(row) if row else None


def _select_gst_record(connection: sqlite3.Connection, gstin: str) -> dict[str, str] | None:
    connection.row_factory = sqlite3.Row
    row = connection.execute(
        """SELECT gstin, legal_name, trade_name, status, state_code, registration_date
           FROM gst_registry WHERE gstin = ?""",
        (gstin,),
    ).fetchone()
    return dict(row) if row else None


def find_pan_record(pan_number: str) -> dict[str, str] | None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    # Once initialized, normal lookups are read-only. This avoids a write (and
    # database lock) on every document verification request.
    if DB_PATH.is_file():
        try:
            with sqlite3.connect(f"{DB_PATH.as_uri()}?mode=ro", uri=True) as connection:
                seeded_record = _select_record(connection, SEED_RECORD[0])
                if seeded_record:
                    return _select_record(connection, pan_number)
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise

    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS pan_registry (
                pan_number TEXT PRIMARY KEY,
                holder_name TEXT NOT NULL,
                date_of_birth_or_incorporation TEXT NOT NULL
            )"""
        )
        connection.execute(
            """INSERT OR IGNORE INTO pan_registry
               (pan_number, holder_name, date_of_birth_or_incorporation)
               VALUES (?, ?, ?)""",
            SEED_RECORD,
        )
        connection.commit()
        return _select_record(connection, pan_number)


def find_gst_record(gstin: str) -> dict[str, str] | None:
    """Look up GST fixtures; seed fictional data once, then read-only per request."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    if DB_PATH.is_file():
        try:
            with sqlite3.connect(f"{DB_PATH.as_uri()}?mode=ro", uri=True) as connection:
                seeded_record = _select_gst_record(connection, GST_SEED_RECORD[0])
                if seeded_record:
                    return _select_gst_record(connection, gstin)
        except sqlite3.OperationalError as exc:
            if "no such table" not in str(exc).lower():
                raise

    with sqlite3.connect(DB_PATH) as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS gst_registry (
                gstin TEXT PRIMARY KEY,
                legal_name TEXT NOT NULL,
                trade_name TEXT NOT NULL,
                status TEXT NOT NULL,
                state_code TEXT NOT NULL,
                registration_date TEXT NOT NULL
            )"""
        )
        connection.execute(
            """INSERT OR IGNORE INTO gst_registry
               (gstin, legal_name, trade_name, status, state_code, registration_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            GST_SEED_RECORD,
        )
        connection.commit()
        return _select_gst_record(connection, gstin)
