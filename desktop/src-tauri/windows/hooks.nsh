; NEXUS is updated in place, without uninstalling it. Settings, memory and models live in another
; folder, $LOCALAPPDATA\com.walidchyboub.nexus, and nothing in this file touches that folder.

Var UpdatedInPlace

!macro StopNexus
  ; The window ends first. Its service notices, finishes what it is writing, and ends by itself.
  nsis_tauri_utils::KillProcessCurrentUser "${MAINBINARYNAME}.exe"
  Pop $R0
  StrCpy $R1 0
  ${Do}
    nsis_tauri_utils::FindProcessCurrentUser "nexus-service.exe"
    Pop $R0
    ${If} $R0 <> 0
    ${OrIf} $R1 >= 40
      ${ExitDo}
    ${EndIf}
    Sleep 500
    IntOp $R1 $R1 + 1
  ${Loop}
  ${If} $R0 = 0
    nsis_tauri_utils::KillProcessCurrentUser "nexus-service.exe"
    Pop $R0
    Sleep 1000
  ${EndIf}
!macroend

!macro NSIS_HOOK_PREFINISHPAGE
  !define MUI_CUSTOMFUNCTION_GUIINIT OfferUpdateInPlace

  Function OfferUpdateInPlace
    ReadRegStr $ExistingVersion SHCTX "${UNINSTKEY}" "DisplayVersion"
    ${If} $ExistingVersion == ""
    ${OrIf} $PassiveMode = 1
      Return
    ${EndIf}
    nsis_tauri_utils::SemverCompare "${VERSION}" $ExistingVersion
    Pop $VersionCompareResult
    ${If} $VersionCompareResult <> 1
      Return
    ${EndIf}
    ${If} $LANGUAGE = 1036
      StrCpy $R0 "NEXUS $ExistingVersion est installé. Le mettre à jour vers ${VERSION} ?$\n$\nTes réglages, ta mémoire, tes commandes et tes modèles restent en place."
    ${Else}
      StrCpy $R0 "NEXUS $ExistingVersion is installed. Update it to ${VERSION}?$\n$\nYour settings, memory, commands and models stay in place."
    ${EndIf}
    MessageBox MB_OKCANCEL|MB_ICONINFORMATION "$R0" IDOK update
    Quit
    update:
    StrCpy $PassiveMode 1
    StrCpy $UpdateMode 1
    StrCpy $UpdatedInPlace 1
  FunctionEnd
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro StopNexus
  ; Program files only. A file that the new version no longer has must not stay behind.
  RMDir /r "$INSTDIR\service"
!macroend

!macro NSIS_HOOK_POSTINSTALL
  ${If} $UpdatedInPlace = 1
    nsis_tauri_utils::RunAsUser "$INSTDIR\${MAINBINARYNAME}.exe" ""
  ${EndIf}
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro StopNexus
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  RMDir /r "$INSTDIR\service"
  RMDir "$INSTDIR"
!macroend
