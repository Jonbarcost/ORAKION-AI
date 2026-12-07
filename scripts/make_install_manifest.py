"""Gera INSTALL_MANIFEST.json (SHA-256 de cada arquivo) na pasta do aplicativo congelado. Uso: <dist/ORAKION>"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from orakion import __version__  # noqa: E402
from orakion.setup.integrity import build_manifest  # noqa: E402

man = build_manifest(Path(sys.argv[1]), __version__)
print(f"{len(man['files'])} arquivos no manifesto de integridade")
