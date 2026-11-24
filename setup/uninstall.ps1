# ShareSafe uninstaller. Started by "Uninstall ShareSafe.bat".
# Stops ShareSafe and removes: start-with-Windows entry, right-click menu, Start Menu + Desktop shortcuts.
# Python, its packages and Tesseract stay installed (other programs may use them).
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

$py = $null
if (Get-Command py -ErrorAction SilentlyContinue) { try { $py = (& py -3 -c "import sys; print(sys.executable)" 2>$null) } catch {} }
if (-not $py) { $cmd = Get-Command python -ErrorAction SilentlyContinue; if ($cmd) { $py = $cmd.Source } }
if (-not $py) { Write-Host "Python not found - nothing to remove." -ForegroundColor Red; exit 1 }

& $py "$Root\ShareSafe.pyw" --uninstall
Write-Host ""
Write-Host "ShareSafe has been removed. (Python and Tesseract were left installed.)" -ForegroundColor Green
Write-Host "You can delete the ShareSafe folder now if you no longer need it."
