from datetime import datetime
from pathlib import Path

import pytest

from autobill.fetch.message import BEIJING, RawMessage
from autobill.parse.abc import AbcHtmlParser
from autobill.store.db import SCHEMA_VERSION, connect, load_bill, save_bill

ABC = sorted((Path(__file__).parent / "fixtures" / "abc").glob("*.eml"))


def parse(path: Path):
    (bill,) = AbcHtmlParser().parse(RawMessage.from_bytes(path.read_bytes()))
    return bill


@pytest.fixture
def conn(tmp_path):
    return connect(tmp_path / "test.db")


@pytest.mark.parametrize("path", ABC, ids=lambda p: p.stem)
def test_round_trip_is_exact(conn, path):
    bill = parse(path)
    bill_id = save_bill(conn, bill, None)
    assert load_bill(conn, bill_id) == bill


def test_money_is_stored_as_text(conn):
    save_bill(conn, parse(ABC[0]), None)
    types = {r[0] for r in conn.execute("SELECT DISTINCT typeof(amount) FROM transactions")}
    assert types == {"text"}
    assert conn.execute("SELECT amount FROM transactions LIMIT 1").fetchone()[0] == "371.53"


def test_same_statement_saved_twice_keeps_one_copy(conn):
    bill = parse(ABC[0])
    first = save_bill(conn, bill, None)
    second = save_bill(conn, bill, None)
    assert first == second
    assert conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0] == 1
    count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    assert count == len(bill.transactions)


def test_update_keeps_reported_at(conn):
    bill = parse(ABC[0])
    sent = datetime(2026, 9, 3, 8, 0, tzinfo=BEIJING)
    bill_id = save_bill(conn, bill.model_copy(update={"reported_at": sent}), None)
    save_bill(conn, bill, None)  # re-imported without reported_at
    assert load_bill(conn, bill_id).reported_at == sent


def test_foreign_keys_cascade(conn):
    bill_id = save_bill(conn, parse(ABC[0]), None)
    conn.execute("DELETE FROM bills WHERE id = ?", (bill_id,))
    assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 0


def test_refuses_newer_schema(tmp_path):
    path = tmp_path / "future.db"
    connect(path).execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    with pytest.raises(RuntimeError):
        connect(path)


def test_version_1_database_is_migrated(tmp_path):
    """A database made by v0.1.0 (schema 1) gains the later tables, keeping its data."""
    path = tmp_path / "old.db"
    old = connect(path)
    save_bill(old, parse(ABC[0]), None)
    for table in ("merchant_overrides", "year_versions", "ai_categories"):
        old.execute(f"DROP TABLE {table}")
    old.execute("DROP TABLE cycle_threads")
    old.execute("DROP TABLE folder_cursors")
    old.execute("DROP TABLE alerts")
    old.execute("DROP TABLE year_reviews")
    old.execute("DROP TABLE parser_versions")
    old.execute("PRAGMA user_version = 1")
    old.close()
    conn = connect(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 8
    assert conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM year_reviews").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM parser_versions").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM cycle_threads").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM folder_cursors").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0] == 1


def test_v7_ai_answers_survive_migration(tmp_path):
    import sqlite3

    from autobill.categories.rules import UNCATEGORISED, load_rules
    from autobill.store.db import MIGRATIONS, SCHEMA

    path = tmp_path / "legacy.db"
    old = sqlite3.connect(path)
    old.executescript(SCHEMA)
    for step in range(2, 8):
        old.executescript(MIGRATIONS[step])
    old.execute("PRAGMA user_version = 7")
    old.execute(
        "INSERT INTO ai_categories VALUES ('Zxy Quux','购物',NULL,'high','',0,"
        "'North','USD','fake','now')"
    )
    old.commit()
    old.close()
    conn = connect(path)
    rules = load_rules(conn)
    assert rules.categorize("ZXY  QUUX", location="north") == "购物"
    assert rules.categorize("Zxy Quux", location="South") == UNCATEGORISED
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    conn.close()
