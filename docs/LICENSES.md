# Inventário de Licenças de Terceiros (0.1.0.dev0)

| Componente | Versão | Licença | Uso | Redistribuição |
|---|---|---|---|---|
| llama.cpp / ggml | b13046 (90cbf22) | MIT | motor de inferência (processo separado) | Sim, com aviso de copyright |
| Qwen2.5-1.5B-Instruct-GGUF | rev 91cad51 | Apache-2.0 | modelo de desenvolvimento F1 | Sim, com LICENSE e NOTICE |
| PySide6 / Qt 6 | 6.8.1 | LGPL-3.0 (ou comercial) | desktop | Sim, ligação dinâmica, permitir substituição; **revisão jurídica pendente** |
| shiboken6 | 6.8.1 | LGPL-3.0 | runtime PySide6 | idem |
| FastAPI | 0.165.2 | MIT | gateway | Sim |
| Starlette | (dep. FastAPI) | BSD-3-Clause | gateway | Sim |
| Uvicorn | 0.54.0 | BSD-3-Clause | gateway | Sim |
| Pydantic / pydantic-core | 2.13.5 | MIT | contratos | Sim |
| httpx / httpcore | 0.29.0 | BSD-3-Clause | cliente do motor | Sim |
| psutil | 7.2.2 | BSD-3-Clause | hardware | Sim |
| gguf-py | 0.19.0 | MIT | metadados GGUF | Sim |
| NumPy | 2.5.3 | BSD-3-Clause | dep. gguf | Sim |
| SQLite | stdlib | Domínio público | persistência | Sim |

Lista completa e fixada: `requirements.lock`. SBOM formal (CycloneDX/SPDX): planejado para F9.
Pesos de modelos nunca são versionados no Git; cada manifesto registra licença e autorização de redistribuição.
