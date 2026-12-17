"""Local SQLite snapshots and explicit authenticated, encrypted exports.

The copy is made with SQLite's own backup, never by copying the file: in WAL mode the
newest changes live in autobill.db-wal, and a plain copy of autobill.db leaves them behind.

The copy is taken while the month's e-mail is being built, so it does not yet know that
this month was reported. Restoring it therefore sends that month's e-mail once more -
harmless, and better than the other way round.
"""

from __future__ import annotations

import gzip
import os
import sqlite3
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet

PREFIX = "autobill-"
SUFFIX = ".db.gz"


def database_path(conn: sqlite3.Connection) -> Path | None:
    """Where this connection's database lives; None for an in-memory one (tests)."""
    for _, name, file in conn.execute("PRAGMA database_list"):
        if name == "main":
            return Path(file) if file else None
    return None


def dump(conn: sqlite3.Connection) -> bytes:
    """The whole database as gzip bytes, consistent even while `serve` is writing."""
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "autobill.db"
        copy = sqlite3.connect(target)
        try:
            conn.backup(copy)
        finally:
            copy.close()
        return gzip.compress(target.read_bytes(), 6)


def write(data: bytes, folder: Path, cycle: str, keep: int) -> Path:
    """Keep this month's copy on the server too, and drop the oldest beyond `keep`."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{PREFIX}{cycle}{SUFFIX}"
    target.write_bytes(data)
    stale = sorted(folder.glob(f"{PREFIX}*{SUFFIX}"))[: -keep or None]
    for old in stale:
        old.unlink()
    return target


def name_for(cycle: str) -> str:
    return f"{PREFIX}{cycle}{SUFFIX}"


def _check(data: bytes) -> bytes:
    raw = gzip.decompress(data)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "check.db"
        path.write_bytes(raw)
        conn = sqlite3.connect(path)
        try:
            if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("integrity check failed")
            if conn.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("foreign key check failed")
            conn.execute("SELECT 1 FROM bills LIMIT 0")
        finally:
            conn.close()
    return raw


def _exclusive(path: Path, contents: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(contents)
            handle.flush()
            os.fsync(handle.fileno())
        if path.read_bytes() != contents:
            raise ValueError("read-back mismatch")
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def transfer(database: Path, archive: Path, key_file: Path, *, restore: bool) -> None:
    # Never create an empty source DB or overwrite a live one. No automatic mail or upload.
    key = key_file.resolve(strict=True)
    if any(key.is_relative_to(p.resolve().parent) for p in (database, archive)):
        raise ValueError("keep key outside both data and archive directories")
    cipher = Fernet(key.read_bytes().strip())
    if restore:
        if any(Path(str(database) + ext).exists() for ext in ("-wal", "-shm", "-journal")):
            raise ValueError("existing SQLite sidecars")
        _exclusive(database, _check(cipher.decrypt(archive.read_bytes())))
        return
    conn = sqlite3.connect(database.resolve(strict=True).as_uri() + "?mode=ro", uri=True)
    try:
        token = cipher.encrypt(dump(conn))
    finally:
        conn.close()
    _check(cipher.decrypt(token))
    _exclusive(archive, token)
