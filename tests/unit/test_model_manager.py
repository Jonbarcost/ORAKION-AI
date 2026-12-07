import pytest

from orakion.errors import InvalidRequest, ModelIntegrityError, NoModelAvailable
from orakion.guardian.audit import AuditLog
from orakion.model_manager.catalog import ModelCatalog
from orakion.storage.db import open_database
from orakion.util import sha256_file
from tests.conftest import make_gguf


@pytest.fixture
def catalog(tmp_path):
    db = open_database(tmp_path / "db.sqlite3")
    return ModelCatalog(db, tmp_path / "models", AuditLog(db))


def test_import_reads_metadata_and_copies(catalog, gguf_file):
    m = catalog.import_file(gguf_file, license="MIT", source="local-test")
    assert m.architecture == "llama" and m.context_length == 256 and m.name == "tiny-test"
    assert m.sha256 == sha256_file(gguf_file)
    assert m.managed and m.file_path.startswith(str(catalog.models_dir))
    assert catalog.selected().id == m.id  # primeiro modelo é selecionado
    assert catalog.audit.verify().ok


def test_import_is_deduplicated_by_hash(catalog, gguf_file):
    a = catalog.import_file(gguf_file, license="MIT", source="x")
    b = catalog.import_file(gguf_file, license="MIT", source="x")
    assert a.id == b.id and len(catalog.list()) == 1


def test_wrong_expected_hash_rejected(catalog, gguf_file):
    with pytest.raises(ModelIntegrityError):
        catalog.import_file(gguf_file, license="MIT", source="x", expected_sha256="0" * 64)
    assert catalog.list() == []


def test_non_gguf_rejected(catalog, tmp_path):
    p = tmp_path / "fake.gguf"
    p.write_bytes(b"MZ\x00\x00 not a model")
    with pytest.raises(ModelIntegrityError):
        catalog.import_file(p, license="MIT", source="x")


def test_truncated_gguf_rejected(catalog, gguf_file, tmp_path):
    data = gguf_file.read_bytes()
    p = tmp_path / "trunc.gguf"
    p.write_bytes(data[: len(data) // 3])
    with pytest.raises(ModelIntegrityError):
        catalog.import_file(p, license="MIT", source="x")


def test_symlink_and_missing_license_rejected(catalog, gguf_file, tmp_path):
    link = tmp_path / "link.gguf"
    link.symlink_to(gguf_file)
    with pytest.raises(InvalidRequest):
        catalog.import_file(link, license="MIT", source="x")
    with pytest.raises(InvalidRequest):
        catalog.import_file(gguf_file, license=" ", source="x")


def test_corruption_detected_by_verify(catalog, gguf_file):
    m = catalog.import_file(gguf_file, license="MIT", source="x")
    with open(m.file_path, "r+b") as f:
        f.seek(-4, 2)
        f.write(b"\xff\xff\xff\xff")
    r = catalog.verify(m.id)
    assert not r["ok"] and r["status"] == "corrupt"
    with pytest.raises(NoModelAvailable):
        catalog.selected()


def test_select_remove_and_rollback(catalog, gguf_file, tmp_path):
    a = catalog.import_file(gguf_file, license="MIT", source="x")
    b = catalog.import_file(make_gguf(tmp_path / "b.gguf", name="other", n=128), license="Apache-2.0", source="y")
    catalog.select(b.id)
    assert catalog.selected().id == b.id
    catalog.select(a.id)  # rollback para o anterior
    assert catalog.selected().id == a.id
    catalog.remove(a.id)
    assert not (catalog.models_dir / a.file_path.split("/")[-1]).exists()
    with pytest.raises(NoModelAvailable):
        catalog.selected()
