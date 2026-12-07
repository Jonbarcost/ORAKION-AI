from orakion.guardian.redact import redact, redact_text


def test_redacts_common_secrets():
    s = redact_text("Authorization: Bearer abc.def token=xyz senha: 1234 --api-key KEY123 sk-ABCDEFGHIJKLMNOPQRST")
    for leaked in ("abc.def", "xyz", "1234", "KEY123", "sk-ABCDEFGHIJKLMNOPQRST"):
        assert leaked not in s


def test_redact_nested_keys():
    out = redact({"a": {"password": "p", "ok": "visivel"}, "l": ["token=t1"]})
    assert out["a"]["password"] == "[REDACTED]" and out["a"]["ok"] == "visivel"
    assert "t1" not in out["l"][0]
