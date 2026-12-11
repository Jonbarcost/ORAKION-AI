# ADR-0014 — Execução de comandos no computador com política editável pelo proprietário

Estado: **Aceita e implementada em parte (2026-12-11)**, emendada pela ADR-0015. Data original: 2026-12-09.

**Implementado (testado com dupla de teste e execução real em bash; não homologado):**
- ferramenta `executar_comando` no ciclo agente (ADR-0016), oferecida ao modelo só quando o pedido sugere ação;
- classificador determinístico `orakion/actions/risk.py` (leitura, alteração, profunda, destrutiva; comando
  composto vale pelo trecho mais grave; desconhecido nunca é leitura);
- política `ORAKION_HOME/policy/comandos.toml` com perfis Padrão, Técnico (padrão) e Laboratório, listas de
  permissão e bloqueio, versionada e auditada; perfil escolhido em Configurações;
- confirmação na interface (sim/não ou palavra EXECUTAR), tempo limite, saída guardada, auditoria de cada passo;
- sem interface (gateway/CLI), o que exige confirmação é recusado.

- elevação para administrador (2026-12-11): comando que exige administrador, com o ORAKION sem privilégio, roda
  num PowerShell elevado aberto pelo UAC do Windows (o usuário decide ali, depois da confirmação do ORAKION);
  negar o UAC vira "recusado". No Linux usa `sudo -n`. Desligável na política (`elevar_administrador = false`).
  Testado só com dublês; o caminho real do UAC **ainda não foi executado em Windows físico**.

**Ainda não implementado:** ações tipadas com desfazer (ADR-0015), tarefas longas em segundo plano com progresso.
A política editável, os níveis de risco e as regras de auditoria continuam valendo; a base da execução passa a ser
a camada de ações tipadas da ADR-0015, e a ferramenta `shell` vira a saída de emergência.

## Contexto
O proprietário quer pedir ao ORAK tarefas de administração reais, inclusive profundas: configurar rede,
ajustar PCs, desfragmentar e otimizar discos, consultar e gerenciar espelhamento (RAID/Espaços de
Armazenamento), diagnóstico de hardware. Ele precisa ajustar as regras de bloqueio conforme o trabalho do
dia. O motor já suporta chamadas de ferramenta, o gpt-oss-20b as executa bem e o Guardian já audita ações.
Um modelo local de 20B pode errar um comando, e certos comandos são irreversíveis.

## Decisão
1. **Ferramenta única `shell`** (PowerShell no Windows, bash no Linux), chamada pelo modelo em formato
   estruturado. O modelo **propõe**; quem executa é o núcleo, depois da política e da confirmação.
2. **Toda proposta mostra:** o comando exato, o que ele faz em linguagem simples, o nível de risco, se exige
   administrador e se é reversível. Nada roda sem passar pela política.
3. **Níveis de risco** (classificador determinístico por regras, não pelo modelo):
   - `leitura` — consulta sem alterar nada (ex.: `Get-NetIPConfiguration`, `Get-PhysicalDisk`);
   - `alteracao` — muda configuração reversível (ex.: plano de energia, DNS, serviço);
   - `profunda` — mexe em disco, rede, registro, drivers, contas ou firewall (ex.: `Optimize-Volume`,
     `Set-NetIPAddress`, gerenciamento de espelhamento);
   - `destrutiva` — perde dados ou deixa o sistema sem iniciar (ex.: formatar, limpar disco, apagar
     partição, `bcdedit` destrutivo).
4. **Política editável pelo proprietário**, em `ORAKION_HOME/policy/comandos.toml`, também pela página
   Configurações. Para cada nível: `executar direto`, `confirmar`, `confirmar digitando` ou `bloquear`.
   Mais listas de permissão e de bloqueio por padrão de comando, que se sobrepõem ao nível.
   **Perfis prontos:** `Padrão` (leitura direta; alteração e profunda confirmam; destrutiva bloqueada) e
   `Técnico` (leitura direta; alteração confirma; profunda confirma; destrutiva confirma digitando).
   O proprietário pode criar perfis próprios e trocar de perfil a qualquer momento.
5. **Mudar a política é uma ação protegida:** só pela interface ou pela CLI, nunca a pedido do modelo; cada
   mudança é confirmada, versionada e registrada na auditoria encadeada, com a versão anterior para
   desfazer.
6. **Administrador:** a ORAKION roda sem privilégio. Um comando que exige elevação abre o aviso do Windows
   (UAC) só para aquele comando; o proprietário decide ali.
7. **Tarefas longas** (desfragmentação, verificação de disco, reconstrução de espelho): execução em segundo
   plano com progresso, cancelamento, tempo limite configurável e saída completa guardada.
8. **Reversão:** antes de uma `alteracao`, o núcleo guarda o valor anterior quando for possível obtê-lo e
   oferece desfazer.
9. **Rede:** a regra offline continua valendo para a ORAKION. Comandos que o proprietário rodar e que usem a
   rede (configurar adaptador, ping na rede local) são permitidos pela política; o Guardian continua
   impedindo que a própria ORAKION envie dados para fora.
10. **Auditoria total:** quem pediu, comando, nível, decisão, saída, código de saída e duração.

## Consequências
- O modelo nunca é a barreira de segurança: a política e o classificador determinístico são.
- O perfil `Técnico` dá liberdade para trabalho pesado sem tirar a confirmação do que é irreversível,
  salvo se o próprio proprietário mudar isso.
- Exige testes adversariais no LAB: pedidos ambíguos, comandos encadeados com `;` e `|`, tentativas de o
  modelo alterar a própria política, e textos de documentos tentando induzir comandos.
