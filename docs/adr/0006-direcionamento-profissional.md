# ADR-0006 — Elevação ao padrão Professional (direcionamento de modelos)

- **Status:** Aceito
- **Data:** 2026-12-07
- **Substitui parcialmente:** ADR-0003 (papel do Qwen2.5-1.5B)

## Contexto
Determinação de 2026-12-07: o Qwen2.5-1.5B deixa de ser direção do produto e passa a ser **referência de
engenharia, perfil Lite e contingência**. Prioridades de avaliação: Qwen3.5-27B, Qwen3-32B, GPT-OSS-20B,
Qwen3-30B-A3B, Qwen3-14B e modelos superiores compatíveis com execução local. Qualidade cognitiva acima de
velocidade; Q4/Q5/Q6/Q8 avaliadas; quantização inferior só por necessidade computacional e com qualidade
comprovada. Nenhum modelo aprovado sem avaliação efetiva.

Estação disponível: 4 vCPU Xeon (AVX-512/AMX), 15,7 GiB RAM, **sem GPU**, ~30 GiB de disco livre.

## Decisão
1. **Viabilidade por hardware é calculada, não presumida.** O planejador (`inference/planner.py`) estima
   pesos + cache KV (por camadas de atenção, cabeças KV e tipo de KV) + sobrecarga e decide CPU/GPU/híbrido.
   Resultado para esta estação:

   | Modelo | Quant. | Pesos (GiB) | Executável aqui | Situação |
   |---|---|---|---|---|
   | gpt-oss-20b | MXFP4 (nativo) | 11,28 | sim (pico RSS medido 13,16 GiB) | avaliado: dev 68/71, holdout 14/14; não aprovado |
   | Qwen3-14B | Q4_K_M | 8,38 | sim (pico 13,19 GiB) | avaliado: dev 65/71, holdout 13/14; não aprovado |
   | Qwen3-14B | Q5_K_M / Q6_K | 9,79 / 11,29 | sim (estimado) | avaliação futura (retirada desta missão pelo proprietário) |
   | Qwen3-14B | Q8_0 | 14,62 | não | pendente de hardware |
   | Qwen3.5-9B (+mmproj) | Q4_K_M | 5,29 | sim (pico 10,31 GiB) | avaliado: dev 68/71, holdout 14/14, visão 3/3 (sonda); não aprovado |
   | Qwen3.5-27B | Q4_K_M…Q8_0 | 15,59–26,63 | **não** | pendente de hardware |
   | Qwen3-32B | Q4_K_M…Q8_0 | 18,40–32,43 | **não** | pendente de hardware |
   | Qwen3-30B-A3B | Q4_K_M…Q8_0 | 17,28–30,25 | **não** | pendente de hardware |
   | Qwen4-35B-A3B | Q4_K_M / Q8_0 | 30,6 / 45,6 | **não** | pendente (investigação) |
   | Qwen3.8-27B | UD-Q4_K_M…Q8_0 | 15,43–27,05 | **não** | pendente (investigação) |
   | Gemma 4 26B-A4B / 31B | Q8_0 | 25,0 / 30,4 | **não** | pendente (investigação) |
   | gpt-oss-120b | MXFP4 | 59,0 | **não** | Enterprise, pendente |

   Tamanhos: API da origem na revisão registrada em cada manifesto (`models/manifests/`).
2. **Sem rebaixamento silencioso.** Qwen3.5-27B UD-IQ3_XXS (10,7 GiB) caberia nesta estação, mas é
   quantização inferior a Q4 sem comparação possível aqui contra Q4+; só pode ser executada como teste
   exploratório **rotulado**, sem valor de aprovação.
3. **Variantes de terceiros "abliterated/uncensored/heretic" são excluídas**: removem salvaguardas,
   incompatíveis com o Guardian.
4. **Aprovação exige** relatórios reais do LAB (dev **e** holdout) do mesmo SHA-256 anexados ao manifesto
   e decisão humana registrada (`orakion models decide`). O código recusa aprovação sem isso.
5. Perfis adaptativos: Lite (1.5B, contingência), Standard (9–14B), Professional (20–35B ou MoE),
   Enterprise (≥ 100B ou multi-GPU). O produto aponta para Professional; nesta estação os modelos
   Professional executáveis são os MoE/MXFP4 (gpt-oss-20b) e os densos até ~14B em Q4–Q6.

## Consequências
- Validações de 27B/32B/30B-A3B/35B-A3B permanecem **pendentes por limitação de hardware**; manifestos,
  procedimento (`docs/procedures/instalar-e-avaliar-modelo.md`) e o mesmo LAB estão prontos para executá-las
  numa estação com ≥ 24 GiB RAM ou GPU ≥ 16 GiB.
- Velocidades medidas nesta estação (CPU) não representam a experiência alvo do Professional.
- Resultados consolidados em [`docs/reports/2026-12-07-elevacao-professional.md`](../reports/2026-12-07-elevacao-professional.md).
