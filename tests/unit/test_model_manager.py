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


def test_evaluation_gate_and_approval(catalog, gguf_file):
    from orakion.errors import PolicyDenied

    m = catalog.import_file(gguf_file, license="MIT", source="x")
    assert m.evaluation["status"] == "not_evaluated"
    with pytest.raises(PolicyDenied):
        catalog.decide(m.id, "approved", "parece bom o suficiente")
    rep = {"label": "r1", "config": {"split": "dev", "thinking": False}, "model": {"sha256": m.sha256}, "passed": 8,
           "total": 10, "pass_rate": 0.8, "by_category": {"raciocinio": {"passed": 4, "total": 5}},
           "latency_s": {"p50": 1.0}}
    with pytest.raises(ModelIntegrityError):
        catalog.attach_evaluation(m.id, {**rep, "model": {"sha256": "0" * 64}})
    m = catalog.attach_evaluation(m.id, rep)
    assert m.evaluation["status"] == "evaluated" and m.evaluation["runs"][0]["by_category"]["raciocinio"] == 0.8
    with pytest.raises(PolicyDenied):  # falta holdout
        catalog.decide(m.id, "approved", "aprovado pelo dev apenas")
    # holdout parcial (subconjunto de cenários) não basta para aprovar
    catalog.attach_evaluation(m.id, {**rep, "label": "r2p", "config": {"split": "holdout", "ids": ["x-1"]}})
    with pytest.raises(PolicyDenied):
        catalog.decide(m.id, "approved", "holdout só parcial")
    with pytest.raises(PolicyDenied):  # autorização experimental também exige holdout completo
        catalog.authorize_experimental(m.id, "uso supervisionado pelo proprietário")
    catalog.attach_evaluation(m.id, {**rep, "label": "r2", "config": {"split": "holdout", "thinking": False}})
    # autorização experimental: uso supervisionado, SEM homologar
    m = catalog.authorize_experimental(m.id, "uso supervisionado pelo proprietário",
                                       config={"reasoning_effort": "low"})
    assert m.evaluation["status"] == "evaluated" and catalog.product_status(m) == "experimental"
    assert m.governance["authorization"]["level"] == "experimental"
    # homologação continua exigindo revisão independente
    with pytest.raises(PolicyDenied):
        catalog.decide(m.id, "approved", "aprovado com dev e holdout reais")
    catalog.record_review(m.id, "revisor-independente", "approved", "conferiu avaliadores e relatórios")
    m = catalog.decide(m.id, "approved", "aprovado com dev e holdout reais")
    assert m.evaluation["status"] == "approved" and m.evaluation["decided_by"] == "usr_local"
    assert catalog.product_status(m) == "homologado"


def test_lab_only_restriction_blocks_authorization_and_product(catalog, gguf_file):
    from orakion.errors import PolicyDenied

    m = catalog.import_file(gguf_file, license="MIT", source="x")
    rep = {"label": "r", "config": {"split": "dev"}, "model": {"sha256": m.sha256}, "passed": 1, "total": 1,
           "pass_rate": 1.0, "by_category": {}, "latency_s": {"p50": 1.0}}
    catalog.attach_evaluation(m.id, rep)
    catalog.attach_evaluation(m.id, {**rep, "config": {"split": "holdout"}})
    m = catalog.restrict(m.id, ["lab_only"], "restrito ao laboratório pelo proprietário")
    assert catalog.product_status(m) == "laboratório"
    with pytest.raises(PolicyDenied):
        catalog.authorize_experimental(m.id, "tentativa indevida de autorizar")
    with pytest.raises(InvalidRequest):
        catalog.restrict(m.id, ["qualquer"], "restrição inexistente")


def test_mmproj_and_roles(catalog, gguf_file, tmp_path):
    proj = make_gguf(tmp_path / "proj.gguf", name="proj", n=16)
    m = catalog.import_file(gguf_file, license="MIT", source="x", mmproj=proj)
    assert "vision" in m.roles and m.extra_files[0]["kind"] == "mmproj"
    assert m.extra_files[0]["path"].startswith(str(catalog.models_dir))
    assert catalog.verify(m.id)["ok"]
    with pytest.raises(InvalidRequest):
        catalog.update_profile(m.id, roles=["general", "telepathy"])


def test_split_gguf_requires_all_shards(catalog, tmp_path):
    a = make_gguf(tmp_path / "M-00001-of-00002.gguf", name="M", n=16)
    with pytest.raises(InvalidRequest):
        catalog.import_file(a, license="MIT", source="x")
    make_gguf(tmp_path / "M-00002-of-00002.gguf", name="M", n=32)
    m = catalog.import_file(a, license="MIT", source="x")
    shard = m.extra_files[0]
    assert shard["kind"] == "shard" and shard["path"].endswith(f"{m.sha256[:16]}-M-00002-of-00002.gguf")


def test_versioned_manifest_carries_owner_decisions(catalog, gguf_file):
    """Instalação a partir do pacote: avaliações e decisões do proprietário vêm do manifesto do MESMO arquivo."""
    m = catalog.import_file(gguf_file, license="MIT", source="x")
    run = {"label": "d", "split": "dev", "subset": False, "passed": 9, "total": 10, "pass_rate": 0.9}
    versioned = {"sha256": m.sha256, "roles": ["general"], "evaluation": {"runs": [run, {**run, "split": "holdout"}]},
                 "governance": {"authorization": {"level": "experimental", "roles": ["general"],
                                                  "config": {"reasoning_effort": "low"}}, "restrictions": []}}
    with pytest.raises(ModelIntegrityError):
        catalog.apply_versioned_manifest(m.id, {**versioned, "sha256": "0" * 64})
    m = catalog.apply_versioned_manifest(m.id, versioned)
    assert catalog.product_status(m) == "experimental" and m.evaluation["status"] == "evaluated"
