"""Conhecimento documental offline v2 (M-0003): extratores, diretórios e recuperação híbrida.

A busca semântica aqui usa uma DUPLA DE TESTE de embeddings (determinística); a prova com o modelo real de
embedding está em scripts/validate_knowledge.py e no relatório M-0003.
"""

from pathlib import Path

import numpy as np
import pytest

from orakion.errors import InvalidRequest
from orakion.knowledge.extract import extract
from orakion.storage.db import LOCAL_USER_ID as U

FIX = Path(__file__).resolve().parent.parent / "fixtures"


class ConceptEmbedder:
    """DUPLA DE TESTE: vetor por 'conceito' (sinônimos mapeados à mesma dimensão)."""

    model_id = "test-embedder"
    CONCEPTS = [("pressão", "bar", "psi", "pressurização"), ("gerador", "energia", "eletricidade"),
                ("selo", "vedação", "vazamento"), ("backup", "cópia", "restauração")]

    def __init__(self):
        self.calls = 0

    def embed(self, texts, *, query=False):
        self.calls += 1
        out = []
        for t in texts:
            low = t.lower()
            v = np.array([sum(low.count(w) for w in c) for c in self.CONCEPTS] + [0.05], dtype=np.float32)
            out.append(v / np.linalg.norm(v))
        return np.array(out)


def test_extractors_pdf_docx_xlsx_csv_json_code(tmp_path):
    pdf = extract(FIX / "manual-bomba.pdf")
    assert pdf.kind == "pdf" and "## Página 1" in pdf.text and "3 bar" in pdf.text
    dx = extract(FIX / "manual-bomba.docx")
    assert dx.kind == "docx" and "Manual da bomba P-7" in dx.text and "## Operação" in dx.text
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Custos"
    ws.append(["Item", "Valor (R$)"])
    ws.append(["Câmera IP", 450])
    ws.append(["NVR 16 canais", 2100])
    wb.save(tmp_path / "orc.xlsx")
    x = extract(tmp_path / "orc.xlsx")
    assert "## Planilha: Custos" in x.text and "[linha 3] Item: NVR 16 canais; Valor (R$): 2100" in x.text
    (tmp_path / "a.csv").write_text("cliente;cidade\nAlfa;Niterói\nBeta;Rio\n", encoding="utf-8")
    c = extract(tmp_path / "a.csv")
    assert "[linha 3] cliente: Beta; cidade: Rio" in c.text
    (tmp_path / "c.json").write_text('{"nvr": {"canais": 16, "discos": ["4TB", "8TB"]}}')
    j = extract(tmp_path / "c.json")
    assert 'nvr.discos[1] = "8TB"' in j.text
    (tmp_path / "s.py").write_text("def soma(a, b):\n    return a + b\n")
    assert extract(tmp_path / "s.py").kind == "code"
    (tmp_path / "x.doc").write_bytes(b"\xd0\xcf")
    with pytest.raises(InvalidRequest):
        extract(tmp_path / "x.doc")


def test_pdf_citation_points_to_page(ctx_factory):
    ctx = ctx_factory()
    d = ctx.knowledge.ingest_file(U, FIX / "manual-bomba.pdf")
    assert d["kind"] == "pdf" and d["semantic"]["status"] == "indisponível"
    hits = ctx.knowledge.retrieve(U, "Qual a pressão de operação da bomba P-7?")
    assert hits and hits[0].heading == "Página 1" and "3 bar" in hits[0].content
    assert hits[0].method == "lexical"


def test_directory_ingestion_skips_hidden_and_reports(ctx_factory, tmp_path):
    ctx = ctx_factory()
    root = tmp_path / "docs"
    (root / "sub").mkdir(parents=True)
    (root / ".git").mkdir()
    (root / "a.md").write_text("# A\n\nO gerador é testado às sextas.")
    (root / "sub" / "b.txt").write_text("Backup diário às 23h.")
    (root / ".git" / "config").write_text("x")
    (root / "img.png").write_bytes(b"\x89PNG")
    (root / "quebrado.pdf").write_bytes(b"%PDF-1.4 x")
    rep = ctx.knowledge.ingest_directory(U, root)
    assert sorted(x["file"] for x in rep["indexed"]) == ["a.md", "sub/b.txt"]
    assert [x["file"] for x in rep["failed"]] == ["quebrado.pdf"]
    rep2 = ctx.knowledge.ingest_directory(U, root)
    assert len(rep2["duplicates"]) == 2 and not rep2["indexed"]


def test_hybrid_retrieval_finds_paraphrase(ctx_factory):
    ctx = ctx_factory()
    emb = ConceptEmbedder()
    ctx.knowledge._embedder_provider = lambda: emb  # noqa: SLF001
    ctx.knowledge.ingest_text(U, "# Bomba\n\nA bomba P-7 trabalha a 3 bar.", title="bomba")
    ctx.knowledge.ingest_text(U, "# Gerador\n\nO gerador do prédio B é testado às sextas.", title="gerador")
    st = ctx.knowledge.status(U)
    assert st["vectors"] == 2 and st["semantic"] == "ativa"
    # sem termos em comum com o texto ("pressurização" ≠ "bar"): só a busca semântica encontra
    hits = ctx.knowledge.retrieve(U, "nível de pressurização do equipamento")
    assert hits and hits[0].title == "bomba" and hits[0].method == "semantica" and hits[0].similarity >= 0.45
    both = ctx.knowledge.retrieve(U, "pressão da bomba P-7 em bar")
    assert both[0].title == "bomba" and both[0].method == "hibrida"
    assert all(h.title != "gerador" for h in both)
    lexical_only = ctx.knowledge.retrieve(U, "nível de pressurização do equipamento", semantic=False)
    assert lexical_only == []


def test_embedding_failure_keeps_document(ctx_factory):
    ctx = ctx_factory()

    class Broken:
        model_id = "x"

        def embed(self, *a, **k):
            raise RuntimeError("motor de embedding indisponível")

    ctx.knowledge._embedder_provider = lambda: Broken()  # noqa: SLF001
    d = ctx.knowledge.ingest_text(U, "A bomba P-7 opera a 3 bar.", title="b")
    assert d["semantic"]["status"] == "falha" and d["chunk_count"] == 1
    assert ctx.knowledge.retrieve(U, "bomba P-7 bar")[0].method == "lexical"
