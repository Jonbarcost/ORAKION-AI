# Diagnóstico ORAKION AI 0.3.0.dev0 — 2026-12-08T18:07:08.133Z

**Resultado geral: FAIL**

## Computador
- Sistema: Windows Windows 10 (build 19045) (AMD64)
- Processador: Intel(R) Core(TM) i5-9400 CPU @ 2.90GHz — 6 núcleos físicos, 6 lógicos; instruções: sse4_1, sse4_2, avx, avx2, fma
- Memória: 15.85 GiB (disponível agora: 10.34 GiB)
- GPU: Intel(R) UHD Graphics 630 (1.0 GiB)
- Disco: 167.66 GiB livres (SSD)

## Ajuste automático
- Threads: 6 | contexto: 8192 | modelos carregados ao mesmo tempo: 1

## Saúde
- [OK] database: integridade ok (%USERPROFILE%\AppData\Local\OrakionAI\data\orakion.sqlite3)
- [OK] audit_chain: 3 eventos íntegros
- [OK] engine: ? | 0 modelo(s) residente(s) | orçamento RAM 13.35 GiB, VRAM 0.0 GiB
- [FAIL] model: Nenhum modelo selecionado e pronto. Importe um GGUF com 'orakion models import' e selecione-o.
- [OK] disk: 167.6 GiB livres em %USERPROFILE%\AppData\Local\OrakionAI
- [OK] memory: 10.3 GiB disponíveis de 15.9 GiB
- [OK] network_policy: Offline por política (rede presente; egress bloqueado)
- Conexão externa de teste: BLOQUEADA — bloqueada pelo Guardian (ORK_EGRESS_BLOCKED) em 0.000s

## Modelos

Este relatório fica só neste computador. Envie-o à engenharia apenas se quiser.
