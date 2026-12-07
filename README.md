# ORAKION AI — Local Intelligence System

Plataforma de IA local, privada e offline, com identidade visual **ORAKION COMMAND**. Produto
independente do ORAKION VISION (integração apenas opcional, futura — ADR-0001).

> **Versão 0.2.0.dev0 — elevação ao padrão Professional (experimental, não homologado).**
> Implementado: chat local com motor real (llama.cpp), streaming, cancelamento, histórico pesquisável;
> **arquitetura multimodelos** (planejador CPU/GPU/híbrido, pool com orçamento de RAM/VRAM, classificador de
> tarefas, roteamento por qualidade medida no ORAKION LAB); suporte a raciocínio (Qwen3/3.5, gpt-oss) e chamadas
> de ferramenta no motor; **memória persistente** e **base documental local com citações verificadas** (F3,
> primeiro incremento); ORAKION LAB com 445 cenários (85 autorais + 360 paramétricos); **ORAK**, guia visual
> do ORAKION COMMAND, cujos olhos seguem o cursor e cujas expressões refletem o estado real do núcleo
> e que aponta o caminho com a manga do manto ([relatório e vídeo](docs/reports/2026-12-07-orak.md)); **logo oficial**
> integrado à interface ([ADR-0010](docs/adr/0010-logo-oficial.md)).
> **Nenhum modelo está aprovado.** Os candidatos Professional executáveis nesta estação estão em avaliação; os
> que exigem mais memória (Qwen3.5-27B, Qwen3-32B, Qwen3-30B-A3B…) estão **pendentes de hardware** — ver
> [ADR-0006](docs/adr/0006-direcionamento-profissional.md).
> **Não implementado ainda:** agentes e execução de ferramentas (F4), voz, OCR/PDF, automações, conectores,
> instaladores EXE/DEB. A interface mostra esses itens como "Planejado".

## Fluxo implementado

```
Desktop/CLI/Gateway ─► Core (tarefa + modo + orçamento) ─► Classificador (tipo, complexidade, raciocínio)
   ─► Memória + RAG local (dados delimitados) ─► Roteador (qualidade LAB × viabilidade de memória)
   ─► Pool de modelos (LRU, RAM/VRAM) ─► llama-server (processo isolado, loopback, chave privada)
   ─► streaming ─► verificação de citações ─► SQLite (mensagem + métricas + rota + fontes)
   ─► estado terminal ─► auditoria encadeada
```

## Início Rápido (Linux)

```bash
pip install --require-hashes -r requirements.lock && pip install --no-deps -e .
bash scripts/build_llama_cpp.sh                  # compila o motor (commit fixado) em $ORAKION_HOME/runtime
orakion init
orakion hardware                                 # inventário e perfil proposto
orakion models import /caminho/gpt-oss-20b-MXFP4.gguf \
    --manifest models/manifests/gpt-oss-20b-mxfp4.json   # recusa se o SHA-256 divergir
orakion models plan <id>                         # CPU/GPU/híbrido, KV e contexto neste hardware
orakion route "Refatore esta função e explique"  # qual modelo seria escolhido e por quê
orakion docs ingest manual.md                    # base documental local (citações [D1]…)
orakion memory add "Prefiro respostas objetivas" --kind preference
orakion chat                                     # Ctrl+C cancela só a resposta em curso
orakion desktop                                  # ORAKION COMMAND
orakion doctor --deep && orakion audit verify
```

Outros comandos: `orakion ask`, `orakion sessions list|show|search|export|delete`, `orakion bench`,
`orakion models list|select|verify|remove|show|profile|attach-eval|decide|plan`,
`orakion memory add|list|search|update|forget`, `orakion docs ingest|list|search|remove`, `orakion serve` (gateway em 127.0.0.1, token em
`$ORAKION_HOME/secrets/gateway.token`). Contrato da API: `docs/api/openapi.json`.

Dados ficam em `$ORAKION_HOME` (padrão `~/.local/share/orakion-ai`; Windows `%LOCALAPPDATA%\OrakionAI`),
nunca no diretório de código.

## Modos Cognitivos

| Modo | Status | Parâmetros reais |
|---|---|---|
| Instantâneo | Implementado | 256 tokens, 4 mensagens de contexto, 180 s; prefere o menor modelo viável, sem raciocínio |
| Equilibrado | Implementado | 768 tokens (4096 com raciocínio), 12 mensagens, 300 s (1200 s com raciocínio) |
| Profundo | Implementado | 2048 tokens (8192 com raciocínio), 24 mensagens, 900 s (3600 s), análise estruturada |

Temperatura e amostragem seguem o perfil recomendado de cada família de modelo (`inference/profiles.py`);
o raciocínio é ativado pelo classificador conforme a complexidade e nunca é exibido nem persistido.
| Especialista / Operacional / Auditoria | Planejado (F4) | recusados com `ORK_NOT_IMPLEMENTED` |

## Testes

```bash
pytest tests/unit tests/security tests/contract          # sem pesos (usam dupla de teste declarada)
ORAKION_LLAMA_SERVER=... ORAKION_TEST_MODEL=... pytest tests/integration   # motor e pesos reais
ORAKION_LLAMA_SERVER=... ORAKION_TEST_MODEL=... scripts/run_offline_tests.sh  # dentro de namespace sem rede
python scripts/lab_eval.py modelo.gguf --label x --split dev --out r.json   # ORAKION LAB (ver procedimento)
python scripts/lab_regrade.py laboratory/evaluations/runs/*.json             # reavalia respostas armazenadas
```

Documentação: [ARCHITECTURE.md](ARCHITECTURE.md) · [SECURITY.md](SECURITY.md) · [ROADMAP.md](ROADMAP.md) ·
[AGENTS.md](AGENTS.md) · [CHANGELOG.md](CHANGELOG.md) · [ADRs](docs/adr/) ·
[Relatório F0/F1](docs/reports/2026-12-07-F0-F1-relatorio.md) ·
[Relatório da elevação Professional](docs/reports/2026-12-07-elevacao-professional.md) ·
[Procedimento de instalação/avaliação de modelos](docs/procedures/instalar-e-avaliar-modelo.md)
