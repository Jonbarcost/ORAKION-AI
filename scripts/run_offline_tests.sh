#!/usr/bin/env bash
# Executa as suítes offline + motor real dentro de um namespace de rede isolado (somente loopback).
# Requer: unshare (util-linux) com user namespaces habilitados.
# Variáveis: ORAKION_LLAMA_SERVER, ORAKION_TEST_MODEL.
set -euo pipefail
cd "$(dirname "$0")/.."
for v in HTTP_PROXY HTTPS_PROXY http_proxy https_proxy ALL_PROXY all_proxy NO_PROXY no_proxy; do unset "$v"; done
exec unshare -rn python3 scripts/netns_lo_up.py python3 -m pytest tests/offline tests/integration -m "offline or engine" -v "$@"
