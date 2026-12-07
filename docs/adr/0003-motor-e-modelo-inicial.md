# ADR-0003 — Motor de Inferência e Modelo Inicial

- **Status:** Aceito (modelo de desenvolvimento; reavaliar no LAB)
- **Data:** 2026-12-07

## Contexto
Estação disponível: 4 núcleos Xeon (AVX-512, AMX), 15,7 GiB RAM, **sem GPU**. Hugging Face só foi acessível
após liberação explícita de hosts na estação de preparação.

## Decisão
- Motor: `llama-server` compilado localmente, CPU, sem libcurl, flag `--offline`, porta efêmera em
  127.0.0.1, chave de API aleatória por execução, `-np 1` (fila no Core).
- Modelo F1: **Qwen2.5-1.5B-Instruct Q4_K_M** (Apache-2.0, redistribuível), revisão
  `91cad51170dc346986eccefdc2dd33a9da36ead9`, SHA-256
  `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e` (igual ao etag publicado).
  Manifesto em `models/manifests/`. Pesos fora do Git.
- Motivo: cabe com folga no perfil detectado, permite ciclos rápidos de teste (~16,6 tok/s medidos).

## Limitações conhecidas (medidas)
- Qualidade limitada: LAB smoke-v0 11/12; erro grave em `code-002` (sugeriu `DROP TABLE` para esvaziar
  tabela). Interpretou "modelo de linguagem local" como "de domínio específico" no teste do desktop.
- O candidato 7–8B (Qwen2.5-7B / Llama 3.1 8B) deve ser avaliado no LAB antes de virar padrão Standard.

## Consequências
A arquitetura (memória, histórico, auditoria) não depende do modelo; trocar o GGUF é uma operação do
gerenciador de modelos com rollback por seleção.
