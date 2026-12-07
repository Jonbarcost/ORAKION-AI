# Segurança — Guardian

## Modelo de Ameaças (resumo)

| Ameaça | Controle atual (0.1.0.dev0) | Status | Planejado |
|---|---|---|---|
| Egress/telemetria não autorizados | Política em processo bloqueia conexões/DNS/UDP não-loopback; motor sem libcurl + `--offline`; tentativas auditadas | Testado (unit + namespace sem rede) | Isolamento por SO (firewall/AppArmor), captura de tráfego na homologação |
| Uso indevido do motor por outro processo local | Porta efêmera em 127.0.0.1 + chave aleatória por execução | Testado (401 sem chave) | Socket UNIX/pipe nomeado com permissões |
| Acesso indevido à API local | Token Bearer 0600, comparação em tempo constante, só loopback, validação de Host (anti DNS-rebinding) | Testado | RBAC multiusuário, expiração/revogação, TLS (F7) |
| Vazamento entre usuários/projetos | Consultas filtram por `user_id` na camada de dados (sessões, mensagens, busca, tarefas) | Testado | Escopo por workspace/projeto (F6) |
| Modelo corrompido/adulterado | SHA-256 na importação (vs manifesto), magic GGUF, rejeição de truncados, `verify`/`doctor --deep`, links simbólicos recusados | Testado | Assinaturas quando a fonte publicar |
| Código remoto de modelos | GGUF é só dados; nenhum `trust_remote_code` | Implementado | — |
| Adulteração da auditoria | Cadeia SHA-256 com `prev_hash`; detecção de alteração/remoção | Testado | Ancoragem HMAC com chave do cofre do SO |
| Segredos em logs | Redação de tokens/senhas/chaves; log do motor redigido; prompts não vão para auditoria | Testado | Cofre do SO (Keyring/DPAPI) |
| Prompt injection / documentos maliciosos | N/A (sem RAG/ferramentas nesta versão) | — | Conteúdo recuperado como dado não confiável; quarentena (F3/F4) |
| Abuso de ferramentas | Nenhuma ferramenta exposta; `/v1/tools/execute` responde 501 | — | Registro tipado, sandbox, aprovação determinística (F4) |
| Dependências comprometidas | Versões fixadas com hashes (`requirements.lock`), motor em commit fixado | Implementado | SBOM, varredura de vulnerabilidades, assinatura de pacotes (F9) |
| Falha/OOM do motor | Processo isolado, detecção de queda, reinício limitado (circuit breaker), checagem de memória antes de carregar | Testado (kill real) | Supervisor systemd/serviço Windows |

A autorização **nunca** depende de permissões declaradas pelo LLM. O modelo não tem ferramentas nesta versão,
e o prompt de sistema instrui a não afirmar ações; a garantia, porém, é estrutural (não há executor), não o prompt.

## Relato de Vulnerabilidades
Abrir issue privada no repositório ou contatar o mantenedor. Não publicar detalhes antes da correção.
