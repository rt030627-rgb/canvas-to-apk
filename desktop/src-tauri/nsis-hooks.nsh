; c2a installer lifecycle hook: stop processes from the previous installation.
; /T ensures any descendants of the sidecar are also terminated. nsExec runs
; taskkill without opening a visible console window.
!macro NSIS_HOOK_PREINSTALL
  nsExec::ExecToLog 'taskkill.exe /IM c2a-desktop.exe /T /F'
  nsExec::ExecToLog 'taskkill.exe /IM c2a-sidecar.exe /T /F'
!macroend

; Stop the desktop app and sidecar before uninstall removes their files.
!macro NSIS_HOOK_PREUNINSTALL
  nsExec::ExecToLog 'taskkill.exe /IM c2a-desktop.exe /T /F'
  nsExec::ExecToLog 'taskkill.exe /IM c2a-sidecar.exe /T /F'
!macroend
