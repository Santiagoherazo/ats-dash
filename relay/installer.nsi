; Instalador de ATS Dash Server (NSIS 3, Unicode)
Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"

!define APPNAME "ATS Dash Server"
!define APPEXE "ats-dash-server.exe"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\ATSDashServer"

Name "${APPNAME}"
OutFile "ATS-Dash-Server-Setup.exe"
InstallDir "$PROGRAMFILES64\ATS Dash Server"
InstallDirRegKey HKLM "${UNINSTKEY}" "InstallLocation"
RequestExecutionLevel admin
SetCompressor /SOLID lzma

!define MUI_ABORTWARNING
!define MUI_ICON "..\desktop\build\icon.ico"
!define MUI_UNICON "..\desktop\build\icon.ico"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\ats-dash-server.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Abrir ATS Dash Server ahora"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

Section "Servidor ATS Dash" SecMain
  SetRegView 64
  SetOutPath "$INSTDIR"
  File /r "dist\ATS-Dash-Server\*"

  ; El propio servidor busca ATS (incluidas bibliotecas de Steam en otros discos)
  ; y copia scs-telemetry.dll a bin\win_x64\plugins.
  nsExec::ExecToLog '"$INSTDIR\ats-dash-server.exe" --install-plugin'

  ; Reglas de firewall para que el celular pueda entrar por la LAN.
  nsExec::ExecToLog 'netsh advfirewall firewall delete rule name="ATS Dash Server TCP"'
  nsExec::ExecToLog 'netsh advfirewall firewall delete rule name="ATS Dash Server UDP"'
  nsExec::ExecToLog 'netsh advfirewall firewall add rule name="ATS Dash Server TCP" dir=in action=allow protocol=TCP localport=8765 profile=any'
  nsExec::ExecToLog 'netsh advfirewall firewall add rule name="ATS Dash Server UDP" dir=in action=allow protocol=UDP localport=49321 profile=any'

  CreateDirectory "$SMPROGRAMS\ATS Dash Server"
  CreateShortcut "$SMPROGRAMS\ATS Dash Server\ATS Dash Server.lnk" "$INSTDIR\${APPEXE}" "--open-browser" "$INSTDIR\${APPEXE}" 0
  CreateShortcut "$SMPROGRAMS\ATS Dash Server\Instalar plugin en ATS.lnk" "$INSTDIR\install_plugin.bat" "" "$INSTDIR\${APPEXE}" 0
  CreateShortcut "$SMPROGRAMS\ATS Dash Server\Abrir puertos de red.lnk" "$INSTDIR\abrir_firewall.bat" "" "$INSTDIR\${APPEXE}" 0
  CreateShortcut "$SMPROGRAMS\ATS Dash Server\Desinstalar.lnk" "$INSTDIR\Uninstall.exe"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\${APPEXE}"
  WriteRegStr HKLM "${UNINSTKEY}" "UninstallString" "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${UNINSTKEY}" "Publisher" "Santi"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayVersion" "1.7"
  WriteRegDWORD HKLM "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINSTKEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetRegView 64
  nsExec::ExecToLog 'netsh advfirewall firewall delete rule name="ATS Dash Server TCP"'
  nsExec::ExecToLog 'netsh advfirewall firewall delete rule name="ATS Dash Server UDP"'
  Delete "$SMPROGRAMS\ATS Dash Server\ATS Dash Server.lnk"
  Delete "$SMPROGRAMS\ATS Dash Server\Instalar plugin en ATS.lnk"
  Delete "$SMPROGRAMS\ATS Dash Server\Abrir puertos de red.lnk"
  Delete "$SMPROGRAMS\ATS Dash Server\Desinstalar.lnk"
  RMDir "$SMPROGRAMS\ATS Dash Server"
  DeleteRegKey HKLM "${UNINSTKEY}"
  RMDir /r "$INSTDIR"
SectionEnd
