# ADR-0011 — Autorização experimental supervisionada, distinta de homologação

- Status: Aceita
- Data: 2026-12-07
- Origem: Missão M-0003, item 02 (decisão do proprietário)

## Contexto
O proprietário autorizou o uso experimental supervisionado de dois modelos:
- o gpt-oss-20b MXFP4 como principal, com esforço baixo;
- o Qwen3.5-9B Q4_K_M como complementar, para visão e alternativa.

Ele também restringiu o Qwen3-14B ao laboratório e manteve o Qwen2.5-1.5B como referência, perfil Lite e
contingência, sem ferramentas. Até aqui, o sistema só conhecia a aprovação (homologação). O proprietário pediu
para distinguir as duas coisas sem enfraquecer os critérios de aprovação.

## Decisão
O manifesto ganha o campo `governance`, separado de `evaluation`.

| Situação | Como se obtém | Requisitos |
|---|---|---|
| **experimental** | `orakion models authorize <id> --why … [--roles …] [--effort low]` | dev **e** holdout **completos** no LAB, do mesmo SHA-256; não pode estar `lab_only` |
| **homologado** | `orakion models decide <id> approved --why …` | dev e holdout completos **e** revisão independente registrada (`orakion models review`) |
| **laboratório** | `orakion models restrict <id> lab_only --why …` | nunca atende o produto: fica fora do roteamento automático, e a seleção manual é recusada |
| `no_tools` | `orakion models restrict <id> no_tools --why …` | o modelo nunca recebe ferramentas operacionais quando a F4 existir |

- **Roteamento.** O roteador usa os papéis autorizados (`authorization.roles`). A ordem de preferência é:
  1. modelo principal para o tipo de tarefa;
  2. modelo homologado;
  3. modelo experimental;
  4. qualidade medida no LAB.

  Um modelo só com o papel `fallback` entra apenas quando nenhum principal cabe nos recursos.
- **Esforço de raciocínio.** A configuração da autorização define o esforço base, por exemplo `low` para o
  gpt-oss-20b. O modo Profundo sobe um nível.
- **Manifestos versionados.** As decisões ficam registradas em `models/manifests/*.json`. Na importação com
  `--manifest`, ou pelo pacote de modelos, elas são aplicadas **somente** se o SHA-256 coincidir.
- **Exposição.** A situação de cada modelo aparece no evento `route` (`governance`) e na interface.
- **Requisito novo.** A homologação passou a exigir revisão independente registrada, o que a torna mais
  rigorosa do que antes, nunca menos.

## Decisões registradas (2026-12-07)

| Modelo | Situação | Papéis | Configuração |
|---|---|---|---|
| gpt-oss-20b MXFP4 | experimental (principal) | general, reasoning, code, planning, document | reasoning_effort=low |
| Qwen3.5-9B Q4_K_M + mmproj | experimental (complementar) | vision, fallback | — |
| Qwen3-14B Q4_K_M | laboratório (`lab_only`) | — | — |
| Qwen2.5-1.5B Q4_K_M | contingência, `no_tools` | fallback | — |

## Consequências
- Nenhum modelo está homologado. A homologação exige revisão independente e validação no hardware físico do
  proprietário.
- A autorização pode ser revogada (`orakion models revoke`). Todas as decisões ficam na auditoria encadeada.
