; ORAKION AI Professional — instalador Windows 11 x64 (NSIS 3, Modern UI 2)
; Instalação por usuário (sem privilégios de administrador): não altera o sistema fora do perfil do usuário.
; Etapas: 1 compatibilidade · 2 diretório · 3 componentes · 4 integridade · 5 modelos · 6 inicialização · 7 conclusão
;
; Compilar: makensis /DVERSION=0.3.0.dev0 /DDIST=<dist\ORAKION> /DOUTFILE=<saida.exe> packaging\windows\installer.nsi

Unicode true
ManifestDPIAware true
SetCompressor /SOLID lzma
RequestExecutionLevel user

!ifndef VERSION
  !define VERSION "0.3.0.dev0"
!endif
!ifndef DIST
  !define DIST "..\..\dist\ORAKION"
!endif
!ifndef OUTFILE
  !define OUTFILE "..\..\dist\ORAKION-AI-Professional-${VERSION}-Setup.exe"
!endif
!define PRODUCT "ORAKION AI Professional"
!define UNINST_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\OrakionAI"
!define MIN_RAM_MB 7600      ; 8 GB nominais
!define REC_RAM_MB 15000     ; 16 GB nominais
!define MIN_DISK_MB 1500     ; aplicação + motor (sem modelos)

Name "${PRODUCT}"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\ORAKION AI"
InstallDirRegKey HKCU "Software\OrakionAI" "InstallDir"
BrandingText "ORAKION COMMAND · Local Intelligence System"
VIProductVersion "0.3.0.0"
VIAddVersionKey "ProductName" "${PRODUCT}"
VIAddVersionKey "FileDescription" "Instalador ${PRODUCT}"
VIAddVersionKey "ProductVersion" "${VERSION} (experimental)"
VIAddVersionKey "CompanyName" "ORAKION"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "ORAKION"

!include "MUI2.nsh"
!include "nsDialogs.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
!include "WinVer.nsh"
!include "FileFunc.nsh"

!define MUI_ICON "art\orakion.ico"
!define MUI_UNICON "art\orakion.ico"
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_BITMAP "art\header.bmp"
!define MUI_HEADERIMAGE_UNBITMAP "art\header.bmp"
!define MUI_WELCOMEFINISHPAGE_BITMAP "art\welcome.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "art\welcome.bmp"
!define MUI_BGCOLOR "0B1221"
!define MUI_TEXTCOLOR "E8EDF5"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_NOAUTOCLOSE

!define MUI_WELCOMEPAGE_TITLE "ORAKION AI Professional"
!define MUI_WELCOMEPAGE_TEXT "Inteligência artificial local, privada e offline.$\r$\n$\r$\nVersão experimental ${VERSION}.$\r$\n$\r$\nA instalação verifica a compatibilidade deste computador, instala o aplicativo e o motor de inferência, confere a integridade dos arquivos e configura os modelos que estiverem na pasta ORAKION-Modelos ao lado deste instalador.$\r$\n$\r$\nNada é enviado para a internet."
!insertmacro MUI_PAGE_WELCOME
Page custom CompatPage CompatLeave
!insertmacro MUI_PAGE_DIRECTORY
!define MUI_PAGE_HEADER_TEXT "Instalação"
!define MUI_PAGE_HEADER_SUBTEXT "Componentes, integridade e configuração dos modelos"
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "ORAKION AI instalada"
!define MUI_FINISHPAGE_TEXT "A instalação terminou.$\r$\n$\r$\nNa primeira abertura, a ORAKION identifica o hardware e ajusta os parâmetros automaticamente. O ORAK, seu assistente visual, orienta os primeiros passos.$\r$\n$\r$\nO relatório de diagnóstico fica em %LOCALAPPDATA%\OrakionAI\logs\diagnostics."
!define MUI_FINISHPAGE_RUN "$INSTDIR\OrakionAI.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Iniciar a ORAKION AI"
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
UninstPage custom un.KeepDataPage un.KeepDataLeave
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "PortugueseBR"

Var Dlg
Var CompatOk
Var CompatText
Var RamMB
Var Avx2
Var PackDir
Var KeepData
Var KeepBox

; ---------------------------------------------------------------- 1. compatibilidade
Function DetectHardware
  ; RAM física: GlobalMemoryStatusEx (MEMORYSTATUSEX = 64 bytes; ullTotalPhys no deslocamento 8)
  System::Alloc 64
  Pop $0
  System::Call "*$0(i 64)"
  System::Call "kernel32::GlobalMemoryStatusEx(p r0) i .r1"
  System::Call "*$0(i, i, l .r2)"
  System::Free $0
  System::Int64Op $2 / 1048576
  Pop $RamMB
  ; AVX2: IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE = 40)
  System::Call "kernel32::IsProcessorFeaturePresent(i 40) i .r3"
  StrCpy $Avx2 $3
FunctionEnd

Function CompatPage
  !insertmacro MUI_HEADER_TEXT "1. Verificação de compatibilidade" "Requisitos deste computador"
  Call DetectHardware
  StrCpy $CompatOk 1
  StrCpy $CompatText ""
  ${If} ${RunningX64}
    StrCpy $CompatText "$CompatText✓ Windows 64 bits$\r$\n"
  ${Else}
    StrCpy $CompatOk 0
    StrCpy $CompatText "$CompatText✗ Requer Windows 64 bits$\r$\n"
  ${EndIf}
  ${If} ${AtLeastWin10}
    StrCpy $CompatText "$CompatText✓ Windows 10/11$\r$\n"
  ${Else}
    StrCpy $CompatOk 0
    StrCpy $CompatText "$CompatText✗ Requer Windows 10 ou 11$\r$\n"
  ${EndIf}
  ${If} $RamMB < ${MIN_RAM_MB}
    StrCpy $CompatOk 0
    StrCpy $CompatText "$CompatText✗ Memória: $RamMB MB (mínimo 8 GB)$\r$\n"
  ${ElseIf} $RamMB < ${REC_RAM_MB}
    StrCpy $CompatText "$CompatText! Memória: $RamMB MB — apenas o perfil Lite será viável (recomendado 16 GB)$\r$\n"
  ${Else}
    StrCpy $CompatText "$CompatText✓ Memória: $RamMB MB$\r$\n"
  ${EndIf}
  ${If} $Avx2 != 0
    StrCpy $CompatText "$CompatText✓ Processador com AVX2$\r$\n"
  ${Else}
    StrCpy $CompatText "$CompatText! Processador sem AVX2: funciona, porém bem mais lento$\r$\n"
  ${EndIf}
  ${If} ${FileExists} "$EXEDIR\ORAKION-Modelos\pack.json"
    StrCpy $PackDir "$EXEDIR\ORAKION-Modelos"
    StrCpy $CompatText "$CompatText✓ Pacote de modelos encontrado: $PackDir$\r$\n"
  ${Else}
    StrCpy $PackDir ""
    StrCpy $CompatText "$CompatText! Pacote de modelos não encontrado ao lado do instalador (pode ser instalado depois)$\r$\n"
  ${EndIf}
  ${If} $CompatOk == 0
    StrCpy $CompatText "$CompatText$\r$\nEste computador não atende aos requisitos mínimos. Nenhuma alteração foi feita."
  ${Else}
    StrCpy $CompatText "$CompatText$\r$\nA ORAKION ajusta threads, contexto e modelos ao hardware na primeira execução."
  ${EndIf}
  nsDialogs::Create 1018
  Pop $Dlg
  ${NSD_CreateLabel} 0 0 100% 100% "$CompatText"
  Pop $0
  nsDialogs::Show
FunctionEnd

Function CompatLeave
  ${If} $CompatOk == 0
    MessageBox MB_ICONSTOP /SD IDOK "Requisitos mínimos não atendidos. A instalação será encerrada sem alterar o sistema."
    Quit
  ${EndIf}
FunctionEnd

; ---------------------------------------------------------------- 3–6. instalação
Section "ORAKION AI" SecMain
  SectionIn RO
  SetOutPath "$INSTDIR"
  DetailPrint "3. Instalando aplicativo, interface, ORAK, assets oficiais e motor llama.cpp…"
  File /r "${DIST}\*.*"
  WriteUninstaller "$INSTDIR\Desinstalar ORAKION AI.exe"

  DetailPrint "4. Verificando a integridade dos arquivos instalados (SHA-256)…"
  nsExec::ExecToLog '"$INSTDIR\orakion.exe" verify-install'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONSTOP /SD IDOK "Arquivos instalados não conferem com o manifesto de integridade. Reinstale a partir de uma cópia íntegra."
    Abort
  ${EndIf}

  ${If} $PackDir != ""
    DetailPrint "5. Copiando o pacote de modelos (pode levar vários minutos)…"
    CreateDirectory "$INSTDIR\models"
    CopyFiles "$PackDir\*.*" "$INSTDIR\models"
    DetailPrint "5. Conferindo o SHA-256 de cada modelo…"
    nsExec::ExecToLog '"$INSTDIR\orakion.exe" pack verify "$INSTDIR\models"'
    Pop $0
    ${If} $0 != 0
      ; /SD: na instalação silenciosa não há janela que bloqueie; o código de saída 3 avisa quem automatiza.
      MessageBox MB_ICONEXCLAMATION /SD IDOK "Algum arquivo do pacote de modelos não confere (veja os detalhes). Os modelos íntegros serão configurados; recopie o pacote depois."
      SetErrorLevel 3
    ${EndIf}
  ${EndIf}

  DetailPrint "6. Configurando hardware, parâmetros e modelos (primeira inicialização)…"
  nsExec::ExecToLog '"$INSTDIR\orakion.exe" setup --quick'
  Pop $0
  ${If} $0 != 0
    DetailPrint "   A configuração será concluída na primeira abertura (o ORAK orienta)."
  ${EndIf}

  CreateDirectory "$SMPROGRAMS\ORAKION AI"
  CreateShortcut "$SMPROGRAMS\ORAKION AI\ORAKION AI.lnk" "$INSTDIR\OrakionAI.exe" "" "$INSTDIR\OrakionAI.exe" 0
  CreateShortcut "$SMPROGRAMS\ORAKION AI\Diagnóstico ORAKION.lnk" "$SYSDIR\cmd.exe" '/k ""$INSTDIR\orakion.exe" diagnose --engine --deep"' "$INSTDIR\OrakionAI.exe" 0
  CreateShortcut "$SMPROGRAMS\ORAKION AI\Desinstalar ORAKION AI.lnk" "$INSTDIR\Desinstalar ORAKION AI.exe"
  CreateShortcut "$DESKTOP\ORAKION AI.lnk" "$INSTDIR\OrakionAI.exe" "" "$INSTDIR\OrakionAI.exe" 0

  WriteRegStr HKCU "Software\OrakionAI" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayName" "${PRODUCT}"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINST_KEY}" "Publisher" "ORAKION"
  WriteRegStr HKCU "${UNINST_KEY}" "DisplayIcon" "$INSTDIR\OrakionAI.exe"
  WriteRegStr HKCU "${UNINST_KEY}" "UninstallString" '"$INSTDIR\Desinstalar ORAKION AI.exe"'
  WriteRegStr HKCU "${UNINST_KEY}" "QuietUninstallString" '"$INSTDIR\Desinstalar ORAKION AI.exe" /S'
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST_KEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${UNINST_KEY}" "EstimatedSize" $0
  DetailPrint "7. Concluído."
SectionEnd

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP /SD IDOK "A ORAKION AI requer Windows 64 bits."
    Abort
  ${EndIf}
  ${If} ${Silent}
    Call DetectHardware
    ${If} ${FileExists} "$EXEDIR\ORAKION-Modelos\pack.json"
      StrCpy $PackDir "$EXEDIR\ORAKION-Modelos"
    ${EndIf}
  ${EndIf}
FunctionEnd

; ---------------------------------------------------------------- desinstalação
Function un.KeepDataPage
  !insertmacro MUI_HEADER_TEXT "Seus dados" "Conversas, memórias e documentos ficam em %LOCALAPPDATA%\OrakionAI"
  nsDialogs::Create 1018
  Pop $Dlg
  ${NSD_CreateLabel} 0 0 100% 40u "Por padrão, seus dados são preservados para uma reinstalação futura. Marque abaixo apenas se quiser apagá-los definitivamente."
  Pop $0
  ${NSD_CreateCheckbox} 0 50u 100% 12u "Apagar também conversas, memórias, documentos e configurações"
  Pop $KeepBox
  nsDialogs::Show
FunctionEnd

Function un.KeepDataLeave
  ${NSD_GetState} $KeepBox $KeepData
FunctionEnd

Section "Uninstall"
  RMDir /r "$INSTDIR\_internal"
  RMDir /r "$INSTDIR\engine"
  RMDir /r "$INSTDIR\models"
  Delete "$INSTDIR\OrakionAI.exe"
  Delete "$INSTDIR\orakion.exe"
  Delete "$INSTDIR\INSTALL_MANIFEST.json"
  Delete "$INSTDIR\Desinstalar ORAKION AI.exe"
  RMDir /r "$INSTDIR"
  Delete "$DESKTOP\ORAKION AI.lnk"
  RMDir /r "$SMPROGRAMS\ORAKION AI"
  DeleteRegKey HKCU "${UNINST_KEY}"
  DeleteRegKey HKCU "Software\OrakionAI"
  ${If} $KeepData == ${BST_CHECKED}
    RMDir /r "$LOCALAPPDATA\OrakionAI"
  ${EndIf}
SectionEnd
