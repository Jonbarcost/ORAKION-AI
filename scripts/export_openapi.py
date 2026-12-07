"""Exporta o contrato OpenAPI do gateway para docs/api/openapi.json (contrato versionado)."""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from tests.conftest import ScriptedEngine  # noqa: E402

from orakion.app import create_app_context  # noqa: E402
from orakion.gateway.app import create_gateway  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    ctx = create_app_context(Path(d), engine=ScriptedEngine(), install_guard=False)
    spec = TestClient(create_gateway(ctx, token="x")).get("/openapi.json").json()
    ctx.db.close()
out = ROOT / "docs" / "api" / "openapi.json"
out.write_text(json.dumps(spec, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(f"{out} ({len(spec['paths'])} caminhos)")
