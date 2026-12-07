# Instaladores

| Alvo | Status | Observação |
|---|---|---|
| Pacote offline de dependências Python (Linux x86_64, CPython 3.13) | **Testado** | `requirements.lock` com hashes; instalação `--no-index --require-hashes` verificada em namespace sem rede |
| Runtime llama.cpp (CPU) | **Implementado** | `scripts/build_llama_cpp.sh` (commit fixado, sem libcurl) |
| Montagem do pacote offline | **Em Desenvolvimento** | `scripts/prepare_offline_bundle.sh`; sem assinatura ainda |
| DEB Ubuntu + serviço systemd | Planejado (F9) | |
| EXE/MSI Windows | Planejado (F9) | requer estação Windows; lock e build do motor próprios |
| Portable | Planejado (opcional) | |
