"""Pacote local de modelos (formato orakion-model-pack/1): pesos GGUF + manifestos versionados + somas SHA-256.

O instalador principal não carrega os pesos (dezenas de GB). Eles seguem num diretório separado, verificável:

    ORAKION-Modelos/
      pack.json                 índice: modelos, arquivos, SHA-256, tamanhos, manifesto de cada um
      manifests/<id>.json       manifesto versionado (avaliação LAB + decisões do proprietário)
      <arquivos .gguf>
      SHA256SUMS                formato do sha256sum (conferível também com certutil/Get-FileHash)

Instalar um pacote = verificar cada SHA-256 e importar no catálogo, aplicando o manifesto do MESMO arquivo.
Nada aqui acessa a rede.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from orakion.errors import InvalidRequest, ModelIntegrityError
from orakion.util import sha256_file, utc_now

FORMAT = "orakion-model-pack/1"
Progress = Callable[[str, int, int], None]  # (etapa, feito, total)


@dataclass
class PackEntry:
    id: str
    manifest: dict
    file: str
    sha256: str
    size_bytes: int
    extra: list[dict]

    @property
    def all_files(self) -> list[tuple[str, str, int]]:
        return [(self.file, self.sha256, self.size_bytes)] + [(e["file"], e["sha256"], e["size_bytes"])
                                                             for e in self.extra]


def _entries_from_manifests(manifests: list[Path]) -> list[PackEntry]:
    out = []
    for p in manifests:
        m = json.loads(p.read_text(encoding="utf-8"))
        if not m.get("sha256") or not m.get("file_name"):
            raise InvalidRequest(f"Manifesto sem arquivo ou SHA-256: {p.name}")
        extra = [{"kind": e["kind"], "file": e["file_name"], "sha256": e["sha256"], "size_bytes": e["size_bytes"]}
                 for e in (m.get("extra_files") or [])]
        out.append(PackEntry(p.stem, m, m["file_name"], m["sha256"], int(m["size_bytes"]), extra))
    return out


def build_pack(out_dir: Path, manifests: list[Path], source_dir: Path, *, link: bool = False,
               progress: Progress | None = None) -> dict:
    """Monta o pacote a partir de arquivos já baixados (verifica o SHA-256 de cada um antes de incluir)."""
    entries = _entries_from_manifests(manifests)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifests").mkdir(exist_ok=True)
    sums = []
    files_total = sum(len(e.all_files) for e in entries)
    done = 0
    for e in entries:
        for name, sha, size in e.all_files:
            src = source_dir / name
            if not src.is_file():
                raise InvalidRequest(f"Arquivo ausente na origem: {src}")
            if src.stat().st_size != size or sha256_file(src) != sha:
                raise ModelIntegrityError(f"{name}: tamanho ou SHA-256 diverge do manifesto")
            dst = out_dir / name
            if not dst.exists():
                if link:
                    dst.hardlink_to(src)
                else:
                    shutil.copyfile(src, dst)
            sums.append(f"{sha}  {name}")
            done += 1
            if progress:
                progress(name, done, files_total)
        (out_dir / "manifests" / f"{e.id}.json").write_text(json.dumps(e.manifest, ensure_ascii=False, indent=2) + "\n",
                                                            encoding="utf-8")
    index = {"format": FORMAT, "created_at": utc_now(),
             "models": [{"id": e.id, "name": e.manifest.get("name"), "manifest": f"manifests/{e.id}.json",
                         "file": e.file, "sha256": e.sha256, "size_bytes": e.size_bytes, "extra": e.extra,
                         "governance": e.manifest.get("governance", {})} for e in entries]}
    (out_dir / "pack.json").write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")
    return index


def read_pack(pack_dir: Path) -> dict:
    p = pack_dir / "pack.json"
    if not p.is_file():
        raise InvalidRequest(f"Pacote de modelos não encontrado em {pack_dir} (falta pack.json).")
    idx = json.loads(p.read_text(encoding="utf-8"))
    if idx.get("format") != FORMAT:
        raise InvalidRequest(f"Formato de pacote desconhecido: {idx.get('format')}")
    return idx


def verify_pack(pack_dir: Path, *, progress: Progress | None = None, quick: bool = False) -> list[dict]:
    """Confere presença, tamanho e (salvo quick) o SHA-256 de cada arquivo. Retorna um item por arquivo."""
    idx = read_pack(pack_dir)
    files = [(m["file"], m["sha256"], m["size_bytes"]) for m in idx["models"]]
    files += [(e["file"], e["sha256"], e["size_bytes"]) for m in idx["models"] for e in m.get("extra", [])]
    out = []
    for i, (name, sha, size) in enumerate(files, 1):
        f = pack_dir / name
        if not f.is_file():
            out.append({"file": name, "ok": False, "status": "ausente"})
        elif f.stat().st_size != size:
            out.append({"file": name, "ok": False, "status": "tamanho divergente"})
        elif quick:
            out.append({"file": name, "ok": True, "status": "tamanho confere (SHA-256 não recalculado)"})
        else:
            ok = sha256_file(f) == sha
            out.append({"file": name, "ok": ok, "status": "SHA-256 confere" if ok else "SHA-256 DIVERGE"})
        if progress:
            progress(name, i, len(files))
    return out


def install_pack(ctx, pack_dir: Path, *, copy: bool = True, progress: Progress | None = None) -> list[dict]:
    """Importa os modelos do pacote no catálogo (verifica SHA-256 e aplica o manifesto versionado)."""
    idx = read_pack(pack_dir)
    results = []
    total = len(idx["models"])
    for i, m in enumerate(idx["models"], 1):
        man = json.loads((pack_dir / m["manifest"]).read_text(encoding="utf-8"))
        mmproj = next((pack_dir / e["file"] for e in m.get("extra", []) if e["kind"] == "mmproj"), None)
        if progress:
            progress(m["name"] or m["file"], i - 1, total)
        model = ctx.catalog.import_file(pack_dir / m["file"], license=man.get("license") or "unknown",
                                        source=man.get("source") or "pacote local", name=man.get("name"),
                                        expected_sha256=m["sha256"], copy=copy, mmproj=mmproj,
                                        license_url=man.get("license_url"),
                                        source_revision=man.get("source_revision"),
                                        redistribution_allowed=man.get("redistribution_allowed"),
                                        roles=man.get("roles"), tier=man.get("tier"))
        model = ctx.catalog.apply_versioned_manifest(model.id, man)
        results.append({"id": model.id, "name": model.name, "status": ctx.catalog.product_status(model)})
    # o principal autorizado vira o selecionado (o roteador decide por tarefa; isto é só a preferência manual)
    principal = next((r for r in results if r["status"] in ("homologado", "experimental")
                      and "general" in (ctx.catalog.get(r["id"]).governance.get("authorization") or {})
                      .get("roles", [])), None)
    if principal:
        ctx.catalog.select(principal["id"])
    if progress:
        progress("concluído", total, total)
    return results
