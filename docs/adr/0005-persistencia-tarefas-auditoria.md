# ADR-0005 — Persistência, Estados de Tarefa e Auditoria

- **Status:** Aceito
- **Data:** 2026-12-07

## Decisão
- SQLite em `$ORAKION_HOME/data/` (fora do código), WAL, chaves estrangeiras, timestamps UTC (`Z`),
  exibição no fuso local. IDs estáveis com prefixo (`ses_`, `msg_`, `tsk_`, `mdl_`, `aud_`, `cor_`).
- Migrações SQL versionadas com checksum; alteração de migração aplicada é detectada; **backup automático
  antes** de aplicar migrações em banco existente; `integrity_check` + `foreign_key_check` após.
- Tarefas: `pending → running → {succeeded, failed, cancelled, interrupted}` (+ `awaiting_approval` reservado
  para F4). Cada transição gravada em `task_steps`. Na inicialização, tarefas não terminais viram
  `interrupted` (não são retomadas às cegas).
- Mensagens guardam status (`complete|cancelled|failed|interrupted`), modelo, métricas e tarefa (procedência).
  Respostas canceladas/falhas não entram no contexto seguinte.
- Histórico pesquisável por FTS5 (`unicode61 remove_diacritics`), sempre filtrado por usuário.
- Auditoria encadeada por SHA-256 (detecção de adulteração/remoção), segredos redigidos, sem conteúdo de
  prompts (apenas tamanhos e IDs).

## Limite conhecido
A cadeia de hash detecta adulteração parcial, mas quem tem escrita total no banco pode recalcular a cadeia.
Ancoragem com HMAC em chave do cofre do SO está planejada (F4/F7).
