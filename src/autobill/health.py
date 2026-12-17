"""Persist incident edges independently of the billing DB. Also runs on the deploy host."""

import argparse
import http.client
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit


def heartbeat(url: str) -> None:
    """Dedicated HTTPS check URL. No redirects, headers with app data or exception details."""
    endpoint = urlsplit(url)
    if endpoint.scheme != "https" or not endpoint.hostname or endpoint.username is not None:
        raise ValueError("HTTPS check URL required")
    with closing(
        http.client.HTTPSConnection(endpoint.hostname, endpoint.port, timeout=5)
    ) as client:
        path = endpoint.path or "/"
        client.request("POST", path + ("?" + endpoint.query if endpoint.query else ""), body=b"")
        if not 200 <= client.getresponse().status < 300:
            raise OSError("heartbeat rejected")


def observe(folder: Path, job: str, success: bool, say=print, *, external=True) -> str:
    try:
        return _observe(folder, job, success, say, external=external)
    except sqlite3.Error:
        say(f"health {job} local status unavailable")
        return ""


def _observe(folder: Path, job: str, success: bool, say=print, *, external=True) -> str:
    """Two consecutive failures open one incident. First success closes it."""
    with closing(sqlite3.connect(folder / "health.sqlite")) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS health (job TEXT PRIMARY KEY, failures INTEGER,"
            "checked_at TEXT, last_success TEXT)"
        )
        row = conn.execute("SELECT failures FROM health WHERE job=?", (job,)).fetchone()
        previous = row[0] if row else 0
        failures = 0 if success else previous + 1
        conn.execute(
            "INSERT INTO health VALUES (?, ?, CURRENT_TIMESTAMP,"
            " CASE WHEN ? THEN CURRENT_TIMESTAMP END)"
            " ON CONFLICT(job) DO UPDATE SET failures=excluded.failures,"
            " checked_at=excluded.checked_at,"
            " last_success=COALESCE(excluded.last_success, health.last_success)",
            (job, failures, success),
        )
    edge = "down" if failures == 2 else "recovered" if success and previous >= 2 else ""
    if edge:
        say(f"health {job} {edge}")
    if success and external and (url := os.getenv(f"AUTOBILL_{job.upper()}_HEARTBEAT_URL")):
        try:
            heartbeat(url)
        except (ValueError, OSError, http.client.HTTPException):
            say(f"health {job} heartbeat unavailable")
    return edge


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("result", choices=["ok", "failed"])
    args = parser.parse_args()
    observe(args.directory, "deploy", args.result == "ok")
