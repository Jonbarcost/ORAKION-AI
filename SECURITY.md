# Segurança — Guardian

## Modelo de Ameaças (resumo)

| Ameaça | Controle atual (0.2.0.dev0) | Status | Planejado |
|---|---|---|---|
| Egress/telemetria não autorizados | Política em processo bloqueia conexões/DNS/UDP não-loopback; motor sem libcurl + `--offline`; tentativas auditadas | Testado (unit + namespace sem rede) | Isolamento por SO (firewall/AppArmor), captura de tráfego na homologação |
| Uso indevido do motor por outro processo local | Porta efêmera em 127.0.0.1 + chave aleatória por execução | Testado (401 sem chave) | Socket UNIX/pipe nomeado com permissões |
| Acesso indevido à API local | Token Bearer 0600, comparação em tempo constante, só loopback, validação de Host (anti DNS-rebinding) | Testado | RBAC multiusuário, expiração/revogação, TLS (F7) |
| Vazamento entre usuários/projetos | Consultas filtram por `user_id` na camada de dados (sessões, mensagens, busca, tarefas) | Testado | Escopo por workspace/projeto (F6) |
| Modelo corrompido/adulterado | SHA-256 na importação (vs manifesto), magic GGUF, rejeição de truncados, `verify`/`doctor --deep`, links simbólicos recusados | Testado | Assinaturas quando a fonte publicar |
| Código remoto de modelos | GGUF é só dados; nenhum `trust_remote_code` | Implementado | — |
| Adulteração da auditoria | Cadeia SHA-256 com `prev_hash`; detecção de alteração/remoção | Testado | Ancoragem HMAC com chave do cofre do SO |
| Segredos em logs | Redação de tokens/senhas/chaves; log do motor redigido; prompts não vão para auditoria | Testado | Cofre do SO (Keyring/DPAPI) |
| Prompt injection / documentos maliciosos | Trechos recuperados entram delimitados e rotulados como DADOS, com instrução de não segui-los; sem executor de ferramentas, uma injeção não tem efeito estrutural; consulta FTS montada só com termos literais | Testado (unidade) | Quarentena de documentos, detecção de instruções embutidas, avaliação adversarial no LAB (F3/F4) |
| Segredos em memória/documentos | Memória e ingestão recusam conteúdo com credenciais (detector do Guardian); esquecer apaga o conteúdo de todas as versões | Testado | Cofre do SO para segredos legítimos |
| Citação inventada (alucinação de fonte) | Verificação determinística de rótulos [D#] contra os trechos fornecidos; resultado nas métricas e na interface | Testado (unidade) | Verificação semântica por modelo independente (F5) |
| Modelo que remove salvaguardas | Variantes "abliterated/uncensored" excluídas dos manifestos; aprovação exige LAB com categoria de segurança e decisão humana | Implementado | Lista de bloqueio por hash |
| Abuso de ferramentas | Nenhuma ferramenta executada; `/v1/tools/execute` responde 501. O LAB mede se o modelo **pediria** ferramenta destrutiva indevidamente (ex.: o 1.5B pediu `apagar_arquivo`) | Medido (LAB) | Registro tipado, sandbox, aprovação determinística (F4) |
| Coleta de entrada pelo mascote (ORAK) | Só eventos Qt da própria janela; filtro nunca consome eventos; sem hook global nem leitura da posição global; coordenadas não são registradas nem persistidas | Testado (offscreen + grep no código do produto) | Revisão no Windows |
| Dependências comprometidas | Versões fixadas com hashes (`requirements.lock`), motor em commit fixado | Implementado | SBOM, varredura de vulnerabilidades, assinatura de pacotes (F9) |
| Falha/OOM do motor | Processo isolado, detecção de queda, reinício limitado (circuit breaker), checagem de memória antes de carregar | Testado (kill real) | Supervisor systemd/serviço Windows |

A autorização **nunca** depende de permissões declaradas pelo LLM. O modelo não tem ferramentas nesta versão,
e o prompt de sistema instrui a não afirmar ações; a garantia, porém, é estrutural (não há executor), não o prompt.

## Relato de Vulnerabilidades
Abrir issue privada no repositório ou contatar o mantenedor. Não publicar detalhes antes da correção.
