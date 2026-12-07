#!/usr/bin/env bash
# Estação de PREPARAÇÃO (conectada): reúne tudo que a instalação offline precisa.
#   bundle/wheels/      wheels Python fixadas (+ requirements.lock com hashes)
#   bundle/runtime/     llama-server compilado (scripts/build_llama_cpp.sh)
#   bundle/models/      GGUF + manifesto + licença (verificados por SHA-256)
#   bundle/MANIFEST.json + SHA256SUMS
# A instalação na máquina-alvo usa: pip install --no-index --find-links wheels --require-hashes -r requirements.lock
# Pacote é por SO/arquitetura/versão do Python (não há binário universal). Assinatura: pendente (F9).
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-dist/offline-bundle-$(uname -s)-$(uname -m)}"
MODEL_FILE="${ORAKION_BUNDLE_MODEL:-}"
mkdir -p "$OUT"/{wheels,runtime,models}
python3 -m pip download --only-binary=:all: -d "$OUT/wheels" -r requirements.lock --require-hashes
python3 -m pip wheel --no-deps -w "$OUT/wheels" .
cp requirements.lock "$OUT/"
bash scripts/build_llama_cpp.sh "$OUT/runtime/llama.cpp"
if [ -n "$MODEL_FILE" ]; then
  cp models/manifests/*.json "$OUT/models/"
  cp "$MODEL_FILE" "$OUT/models/"
fi
(cd "$OUT" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
python3 - "$OUT" <<'PY'
import json, platform, sys, datetime, pathlib
out = pathlib.Path(sys.argv[1])
json.dump({"product": "ORAKION AI", "created_at": datetime.datetime.now(datetime.UTC).isoformat(),
           "os": platform.system(), "arch": platform.machine(), "python": platform.python_version(),
           "signed": False, "files": len((out / "SHA256SUMS").read_text().splitlines())},
          open(out / "MANIFEST.json", "w"), indent=2)
PY
echo "Pacote offline: $OUT"
