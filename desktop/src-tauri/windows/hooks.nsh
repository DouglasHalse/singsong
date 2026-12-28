; The bundled server runs from the install directory and keeps its exe and `_internal` DLLs
; open, so the installer cannot replace them while it lives: the file copies stop on "Error
; opening file for writing" for every locked file and the app then relaunches into a
; half-replaced install. The installer that runs is always the new one, so stopping the server
; here also covers updates away from builds whose shell does not stop its sidecar before
; handing over to the installer. Restart Manager (through the template's CheckIfAppIsRunning)
; ends the process holding that exact path, silent in the updater's passive mode and a prompt
; in an interactive install.
!macro NSIS_HOOK_PREINSTALL
  !insertmacro CheckIfAppIsRunning "$INSTDIR\resources\singsong-server\singsong-server.exe" "${PRODUCTNAME}"
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro CheckIfAppIsRunning "$INSTDIR\resources\singsong-server\singsong-server.exe" "${PRODUCTNAME}"
!macroend
