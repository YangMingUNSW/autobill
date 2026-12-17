import sqlite3

from cryptography.fernet import Fernet
from typer.testing import CliRunner

from autobill.cli import app
from autobill.store.db import connect


def test_encrypted_roundtrip_and_fail_closed(isolated_data_dir, tmp_path):
    for name in ["offsite", "keys", "restore"]:
        (tmp_path / name).mkdir()
    key = tmp_path / "keys" / "secret"
    correct = Fernet.generate_key()
    key.write_bytes(correct)
    archive = tmp_path / "offsite" / "copy.enc"
    target = tmp_path / "restore" / "copy.db"
    src = connect(isolated_data_dir / "autobill.db")
    src.execute("CREATE TABLE sample(value TEXT)")
    src.execute("INSERT INTO sample VALUES ('synthetic')")
    cmd = ["backup-encrypted", str(archive), "--key-file", str(key)]
    run = CliRunner()
    assert run.invoke(app, cmd).exit_code == 0
    nearby = tmp_path / "offsite" / "secret"
    nearby.write_bytes(correct)
    assert (
        run.invoke(
            app, ["backup-encrypted", str(archive.with_suffix(".other")), "--key-file", str(nearby)]
        ).exit_code
        == 1
    )
    original = archive.read_bytes()
    assert b"synthetic" not in original and correct not in original
    assert run.invoke(app, cmd).exit_code == 1
    restore = [*cmd, "--restore-to", str(target)]
    key.write_bytes(Fernet.generate_key())
    assert run.invoke(app, restore).exit_code == 1 and not target.exists()
    key.write_bytes(correct)
    archive.write_bytes(original[:20] + b"!" + original[21:])
    assert run.invoke(app, restore).exit_code == 1 and not target.exists()
    archive.write_bytes(original)
    assert run.invoke(app, restore).exit_code == 0
    assert run.invoke(app, restore).exit_code == 1
    copy = sqlite3.connect(target)
    assert copy.execute("SELECT * FROM sample").fetchall() == [("synthetic",)]
    copy.close()
    src.close()
