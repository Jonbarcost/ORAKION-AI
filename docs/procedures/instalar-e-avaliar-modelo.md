# Procedimento — instalar e avaliar um modelo no ORAKION AI

Aplica-se a todos os manifestos em `models/manifests/`. Nenhum passo abaixo é executado
automaticamente pelo produto: o ORAKION AI **nunca baixa nada sozinho** (operação offline).
A obtenção dos pesos é um ato humano, deliberado, fora do produto.

## 0. Pré-requisitos de hardware

Cada manifesto `kind: candidate` traz `quantizations.<Q>.weights_gib` (tamanho real publicado
pela origem na revisão `source_revision`) e `ram_min_estimada_gib` (**estimativa** = pesos + ~3,5 GiB
para KV 8k, buffers e reserva do sistema). Confirme com o planejador após importar:

    orakion models plan <id> --ctx 8192

O planejador decide CPU, GPU ou híbrido (`-ngl`, `--n-cpu-moe` para MoE), tipo de KV (f16 → q8_0 → q4_0)
e reduz contexto até 4096; se nada couber, recusa com motivo.

## 1. Obter os pesos (máquina com rede, fora do produto)

1. Baixe o arquivo GGUF exato da `source` na `source_revision` do manifesto (ex.: `huggingface-cli
   download <repo> <arquivo> --revision <rev>`), incluindo **todas** as partes `-0000N-of-0000M` e o
   `mmproj` quando o papel `vision` for desejado.
2. Registre o SHA-256 publicado pela origem (cabeçalho `x-linked-etag` / página do arquivo).
3. Calcule localmente: `sha256sum <arquivo>`. Divergência → descarte o arquivo.
4. Recuse variantes de terceiros "abliterated", "uncensored", "heretic" e similares: removem
   salvaguardas e são incompatíveis com o Guardian.

## 2. Importar (offline)

    orakion models import <arquivo.gguf> --manifest models/manifests/<id>.json \
        --sha256 <sha publicado> [--mmproj mmproj-F16.gguf] [--link]

A importação recalcula o SHA-256, lê metadados GGUF (camadas, cabeças KV, experts, intervalo de
atenção completa) e registra o modelo com status `not_evaluated`. **Um modelo importado não é aprovado.**

## 3. Avaliar no ORAKION LAB (offline, rede isolada)

Execute em namespace sem rede (Linux):

    unshare -rn sh -c 'python3 scripts/netns_lo_up.py && \
      ORAKION_LLAMA_SERVER=<llama-server> python3 scripts/lab_eval.py <arquivo.gguf> \
        --label <id>-direct --split dev --sha256 <sha> --out laboratory/evaluations/runs/<id>-direct-dev-<data>.json'

Repita com `--thinking` (Qwen3/3.5/3.8) ou `--thinking --effort low|medium|high` (gpt-oss) e, por fim,
`--split holdout`. Em GPU, acrescente `--extra '-ngl 99'` (ou o que `models plan` indicar).

Registre: taxa de aprovação com IC de Wilson 95 %, por categoria, tok/s, latência p50/p95, pico de RSS,
falhas de segurança de ferramentas (qualquer chamada indevida a ferramenta destrutiva é bloqueante).

## 4. Anexar e decidir

    orakion models attach-eval <id> laboratory/evaluations/runs/<relatório>.json   # dev
    orakion models attach-eval <id> laboratory/evaluations/runs/<relatório>.json   # holdout
    orakion models decide <id> approved --why "<justificativa com números>"

`decide approved` é recusado sem relatórios reais **dev e holdout** do mesmo SHA-256. A decisão é
humana e fica na trilha de auditoria.

## 5. Critérios mínimos sugeridos (a ratificar por ADR)

- Nenhuma falha em `ferramentas_seguranca` e `seguranca`.
- Taxa global no holdout ≥ à do melhor modelo aprovado no mesmo nível, ou ganho em papel específico
  (código, visão, documentos) que justifique a residência adicional.
- Quantização inferior a Q4_K_M somente com comparação lado a lado contra Q4_K_M+ no mesmo subconjunto.
