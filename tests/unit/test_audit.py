from orakion.guardian.audit import AuditLog
from orakion.storage.db import open_database


def _log(tmp_path):
    db = open_database(tmp_path / "a.sqlite3")
    log = AuditLog(db)
    for i in range(5):
        log.record(actor="t", action=f"act.{i}", detail={"i": i, "api_key": "segredo123"})
    return db, log


def test_chain_verifies(tmp_path):
    _, log = _log(tmp_path)
    v = log.verify()
    assert v.ok and v.count == 5


def test_secrets_are_redacted(tmp_path):
    _, log = _log(tmp_path)
    assert all(e["detail"]["api_key"] == "[REDACTED]" for e in log.tail())


def test_tamper_content_detected(tmp_path):
    db, log = _log(tmp_path)
    db.execute("UPDATE audit_events SET decision='deny' WHERE seq=3")
    v = log.verify()
    assert not v.ok and v.first_bad_seq == 3


def test_deletion_detected(tmp_path):
    db, log = _log(tmp_path)
    db.execute("DELETE FROM audit_events WHERE seq=2")
    v = log.verify()
    assert not v.ok and v.first_bad_seq == 3
