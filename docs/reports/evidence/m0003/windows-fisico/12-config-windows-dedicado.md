# Configuração do Windows para uso dedicado à ORAKION

**Data:** 2026-12-08, 19:29. **Autorização:** proprietário, por escrito na sessão.
**Execução:** script elevado (UAC), que registra o estado antes e depois de cada item. O log completo fica fora do
repositório porque contém o caminho do perfil; os valores estão resumidos abaixo.

**Efeito sobre a validação:** estas configurações mudam o Windows em relação a uma instalação padrão. Os
resultados obtidos depois delas são de um **"Windows dedicado, SSD degradado, capacidade máxima"**: valem como
teste funcional, não como homologação.

| # | Configuração | Antes | Depois | Como desfazer (prompt como administrador) |
|---|---|---|---|---|
| 1 | Verificação de disco na inicialização | `chkntfs C:` informou **"C: com problemas"**: volume marcado como sujo | `chkntfs /x C:` (código 0): o C: fica fora do autochk na inicialização | `chkntfs /d`; para reparar: `chkdsk C: /f` (exige reinício) |
| 2 | Reparo automático na inicialização | `recoveryenabled Yes` | `recoveryenabled No` | `bcdedit /set {current} recoveryenabled Yes` |
| 3 | Manutenção automática do Windows | chave `MaintenanceDisabled` inexistente | `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Schedule\Maintenance\MaintenanceDisabled = 1` (DWORD) | `reg delete "HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Schedule\Maintenance" /v MaintenanceDisabled /f` |
| 3a | Tarefas `\Microsoft\Windows\TaskScheduler\Regular Maintenance` e `Idle Maintenance` | **não existem nesta instalação**: o `schtasks` elevado responde "não existe no sistema" | nada a alterar; a chave do item 3 desliga a manutenção automática | — |
| 4 | Windows Update pausado | nenhuma pausa; `FlightSettingsMaxPauseDays` ausente, então o padrão é 35 dias | `HKLM\SOFTWARE\Microsoft\WindowsUpdate\UX\Settings`: `Pause{Updates,Feature,Quality}...StartTime = 2026-12-08T22:29:33Z`, fim/expiração `2027-01-12T22:29:33Z` (35 dias) | Configurações › Windows Update › "Retomar atualizações", ou apagar os 6 valores `Pause*` |
| 4a | Sem reinício automático | política inexistente | `HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU\NoAutoRebootWithLoggedOnUsers = 1` | `reg delete "HKLM\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU" /v NoAutoRebootWithLoggedOnUsers /f` |
| 5 | Plano de energia | Equilibrado (`381b4222-f694-41f0-9685-ff5bb260df2e`) | Alto desempenho (`8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c`) | `powercfg /setactive 381b4222-f694-41f0-9685-ff5bb260df2e` |
| 5a | Suspensão e hibernação (na tomada) | hibernação disponível; tempos padrão do plano | `standby-timeout-ac 0`, `hibernate-timeout-ac 0`, `powercfg /hibernate off`; sem `hiberfil.sys` | `powercfg /hibernate on`; `powercfg /change standby-timeout-ac 30` (ou o valor desejado) |
| 6 | Exclusões do Microsoft Defender | nenhuma exclusão; Tamper Protection desligada | pastas: `C:\ORAKION-Teste`, `%LOCALAPPDATA%\OrakionAI`, `%LOCALAPPDATA%\Programs\ORAKION AI`; processos: `llama-server.exe`, `orakion.exe`, `OrakionAI.exe`; proteção em tempo real **continua ativa** | `Remove-MpPreference -ExclusionPath <pasta>` e `Remove-MpPreference -ExclusionProcess <processo>` |

**O que não foi alterado:**
- o Guardian da ORAKION (política de saída bloqueada), que faz parte do produto;
- a proteção em tempo real do Defender, que continua ligada;
- o firewall do Windows.

**Riscos registrados:**
- **Itens 1 e 2:** o NTFS já registra corrupção (eventos 55, 98 e 130 após o reinício das 19:18, `11-reparo-modelos.log`
  e `10-`), e o volume está marcado como sujo. Sem autochk e sem reparo automático, o Windows deixa de corrigir o
  sistema de arquivos na inicialização. Se o dano aumentar, o PC pode não voltar a iniciar sozinho.
- **Item 6:** os arquivos baixados para `C:\ORAKION-Teste` deixam de passar pela verificação em tempo real.
