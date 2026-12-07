#!/usr/bin/env bash
# Compila o motor llama.cpp (llama-server) em commit FIXADO, sem libcurl (o motor não baixa nada).
# Executar na estação de preparação (com acesso ao GitHub) ou a partir de um tarball do código-fonte.
# Saída: $ORAKION_HOME/runtime/llama.cpp/ (ou diretório informado em $1)
set -euo pipefail
LLAMA_TAG="b13046"
LLAMA_COMMIT="90cbf22e99562f00938dfbc679994686301a49ed"
OUT="${1:-${ORAKION_HOME:-$HOME/.local/share/orakion-ai}/runtime/llama.cpp}"
SRC="${LLAMA_SRC:-$(mktemp -d)/llama.cpp}"
BACKEND="${ORAKION_BACKEND:-cpu}"   # cpu | cuda | vulkan

if [ ! -d "$SRC/.git" ]; then
  git clone --depth 1 --branch "$LLAMA_TAG" https://github.com/ggml-org/llama.cpp "$SRC"
fi
actual="$(git -C "$SRC" rev-parse HEAD)"
if [ "$actual" != "$LLAMA_COMMIT" ]; then
  echo "ERRO: commit $actual difere do fixado $LLAMA_COMMIT" >&2; exit 1
fi
flags=(-DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF
       -DLLAMA_BUILD_SERVER=ON -DGGML_NATIVE="${GGML_NATIVE:-OFF}")
case "$BACKEND" in
  cuda) flags+=(-DGGML_CUDA=ON) ;;
  vulkan) flags+=(-DGGML_VULKAN=ON) ;;
esac
cmake -S "$SRC" -B "$SRC/build" "${flags[@]}"
cmake --build "$SRC/build" -j"$(nproc)" --target llama-server
mkdir -p "$OUT"
cp -a "$SRC/build/bin/llama-server" "$SRC"/build/bin/*.so* "$OUT/" 2>/dev/null || cp -a "$SRC/build/bin/llama-server" "$OUT/"
cp "$SRC/LICENSE" "$OUT/LICENSE.llama.cpp"
(cd "$OUT" && sha256sum llama-server *.so* 2>/dev/null > SHA256SUMS || sha256sum llama-server > SHA256SUMS)
echo "{\"tag\":\"$LLAMA_TAG\",\"commit\":\"$LLAMA_COMMIT\",\"backend\":\"$BACKEND\",\"native\":\"${GGML_NATIVE:-OFF}\"}" > "$OUT/BUILD_INFO.json"
echo "Motor instalado em $OUT"
"$OUT/llama-server" --version 2>&1 | head -2
