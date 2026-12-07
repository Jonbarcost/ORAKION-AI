"""Extração local de texto de documentos (offline, sem serviços externos).

Cada extrator devolve texto com marcadores de seção em Markdown ("## Página 3", "## Planilha: Custos"), que a
segmentação usa como título do fragmento — assim a citação aponta página, planilha ou seção verificável.

Formatos: PDF (pypdf), Word .docx (python-docx), Excel .xlsx (openpyxl), CSV/TSV, JSON, Markdown/TXT/RST,
logs e código-fonte. Imagens: requerem o modelo de visão (não extraídas aqui; ver ADR-0013).
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from pathlib import Path

from orakion.errors import InvalidRequest

CODE_SUFFIXES = {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs",
                 ".rb", ".php", ".sh", ".ps1", ".bat", ".cmd", ".sql", ".kt", ".swift", ".lua", ".r", ".m",
                 ".vb", ".pl", ".scala", ".dart"}
CONFIG_SUFFIXES = {".toml": "application/toml", ".yaml": "application/yaml", ".yml": "application/yaml",
                   ".ini": "text/plain", ".cfg": "text/plain", ".conf": "text/plain", ".xml": "application/xml",
                   ".html": "text/html", ".htm": "text/html"}
TEXT_SUFFIXES = {".txt": "text/plain", ".md": "text/markdown", ".markdown": "text/markdown", ".rst": "text/x-rst",
                 ".log": "text/plain", ".out": "text/plain"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
MAX_ROWS = 20_000  # linhas de planilha/CSV indexadas por arquivo (o restante é informado como truncado)


@dataclass
class Extracted:
    text: str
    mime: str
    kind: str  # pdf | docx | xlsx | csv | json | code | text | log
    notes: list[str]


def supported(path: Path) -> bool:
    s = path.suffix.lower()
    return s in {".pdf", ".docx", ".xlsx", ".xlsm", ".csv", ".tsv", ".json"} | CODE_SUFFIXES | set(
        CONFIG_SUFFIXES) | set(TEXT_SUFFIXES)


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("cp1252", errors="replace")


def _pdf(raw: bytes) -> Extracted:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as e:  # noqa: BLE001
            raise InvalidRequest("PDF protegido por senha: não é possível extrair o texto.") from e
    parts, empty = [], 0
    for i, page in enumerate(reader.pages, 1):
        t = (page.extract_text() or "").strip()
        if not t:
            empty += 1
            continue
        parts.append(f"## Página {i}\n\n{t}")
    notes = []
    if empty:
        notes.append(f"{empty} página(s) sem texto extraível (provavelmente imagem escaneada; OCR não incluído)")
    if not parts:
        raise InvalidRequest("O PDF não contém texto extraível (parece digitalizado). OCR ainda não é suportado.")
    return Extracted("\n\n".join(parts), "application/pdf", "pdf", notes)


def _docx(raw: bytes) -> Extracted:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    d = docx.Document(io.BytesIO(raw))
    out: list[str] = []
    for block in d.element.body.iterchildren():
        tag = block.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(block, d)
            t = p.text.strip()
            if not t:
                continue
            style = (p.style.name or "").lower() if p.style is not None else ""
            if style.startswith(("heading", "título", "titulo")):
                digits = "".join(ch for ch in style if ch.isdigit())
                out.append("#" * min(int(digits or 1) + 1, 6) + " " + t)
            elif style == "title":
                out.append("# " + t)
            elif "list" in style:
                out.append("- " + t)
            else:
                out.append(t)
        elif tag == "tbl":
            rows = []
            for r in Table(block, d).rows:
                cells = [c.text.strip().replace("\n", " ") for c in r.cells]
                rows.append("| " + " | ".join(cells) + " |")
            if rows:
                out.append("\n".join(rows))
    text = "\n\n".join(out)
    if not text.strip():
        raise InvalidRequest("Documento Word sem texto.")
    return Extracted(text, "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx", [])


def _rows_as_text(header: list[str], rows, start_line: int) -> list[str]:
    lines = []
    for n, row in enumerate(rows, start_line):
        cells = ["" if v is None else str(v).strip() for v in row]
        if not any(cells):
            continue
        pairs = [f"{h or f'col{i + 1}'}: {v}" for i, (h, v) in enumerate(zip(header, cells, strict=False)) if v]
        pairs += [f"col{i + 1}: {v}" for i, v in enumerate(cells[len(header):], len(header)) if v]
        lines.append(f"[linha {n}] " + "; ".join(pairs))
    return lines


def _xlsx(raw: bytes) -> Extracted:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    out, notes = [], []
    for ws in wb.worksheets:
        it = ws.iter_rows(values_only=True)
        header = None
        for row in it:
            if row and any(v is not None and str(v).strip() for v in row):
                header = ["" if v is None else str(v).strip() for v in row]
                break
        if header is None:
            continue
        rows = []
        for i, row in enumerate(it):
            if i >= MAX_ROWS:
                notes.append(f"planilha '{ws.title}' truncada em {MAX_ROWS} linhas")
                break
            rows.append(row)
        body = _rows_as_text(header, rows, 2)
        out.append(f"## Planilha: {ws.title}\n\nColunas: {', '.join(h for h in header if h)}\n\n" + "\n".join(body))
    wb.close()
    if not out:
        raise InvalidRequest("Planilha sem dados.")
    return Extracted("\n\n".join(out), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx",
                     notes)


def _csv(raw: bytes, delimiter: str | None) -> Extracted:
    text = _decode(raw)
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header = next(reader, None) or []
    rows, notes = [], []
    for i, r in enumerate(reader):
        if i >= MAX_ROWS:
            notes.append(f"CSV truncado em {MAX_ROWS} linhas")
            break
        rows.append(r)
    body = _rows_as_text([h.strip() for h in header], rows, 2)
    # blocos de 40 linhas com o cabeçalho repetido como seção: cada fragmento continua interpretável
    blocks = [f"## Linhas {k + 2}–{k + 1 + len(body[k:k + 40])}\n\nColunas: {', '.join(header)}\n\n"
              + "\n".join(body[k:k + 40]) for k in range(0, len(body), 40)]
    return Extracted("\n\n".join(blocks) or ", ".join(header), "text/csv", "csv", notes)


def _json(raw: bytes) -> Extracted:
    try:
        data = json.loads(_decode(raw))
    except json.JSONDecodeError:
        return Extracted(_decode(raw), "application/json", "json", ["JSON inválido: indexado como texto"])
    lines: list[str] = []

    def walk(v, path: str) -> None:
        if len(lines) >= MAX_ROWS:
            return
        if isinstance(v, dict):
            for k, x in v.items():
                walk(x, f"{path}.{k}" if path else str(k))
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, f"{path}[{i}]")
        else:
            lines.append(f"{path or '(raiz)'} = {json.dumps(v, ensure_ascii=False)}")

    walk(data, "")
    return Extracted("\n".join(lines), "application/json", "json", [])


def extract(path: Path, raw: bytes | None = None) -> Extracted:
    s = path.suffix.lower()
    raw = raw if raw is not None else path.read_bytes()
    if s == ".pdf":
        return _pdf(raw)
    if s == ".docx":
        return _docx(raw)
    if s in (".xlsx", ".xlsm"):
        return _xlsx(raw)
    if s in (".csv", ".tsv"):
        return _csv(raw, "\t" if s == ".tsv" else None)
    if s == ".json":
        return _json(raw)
    if s in CODE_SUFFIXES:
        return Extracted(f"## Arquivo {path.name}\n\n" + _decode(raw), "text/x-source", "code", [])
    if s in CONFIG_SUFFIXES:
        return Extracted(_decode(raw), CONFIG_SUFFIXES[s], "text", [])
    if s in TEXT_SUFFIXES:
        return Extracted(_decode(raw), TEXT_SUFFIXES[s], "log" if s in (".log", ".out") else "text", [])
    if s in IMAGE_SUFFIXES:
        raise InvalidRequest("Imagens são lidas pelo modelo de visão na conversa (anexo); a indexação de imagens "
                             "na base de conhecimento ainda está em desenvolvimento.", detail={"status": "Planejada"})
    if s in (".doc", ".xls", ".ppt", ".pptx", ".odt", ".ods"):
        raise InvalidRequest(f"Formato {s} não suportado: salve como .docx, .xlsx ou PDF.")
    raise InvalidRequest(f"Formato {s or '(sem extensão)'} não suportado.")
