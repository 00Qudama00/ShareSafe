# ShareSafe installer (current user, no admin rights needed). Started by "Install ShareSafe.bat".
# Steps: 1) Python  2) Python packages  3) Tesseract OCR engine  4) shortcuts, right-click menu,
#        start with Windows, and start ShareSafe now.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)

function Say($msg, $color = "White") { Write-Host $msg -ForegroundColor $color }
function Ask($question) {
    $a = Read-Host "$question (Y/N)"
    return $a -match '^(y|yes)$'
}
function Has-Winget { return [bool](Get-Command winget -ErrorAction SilentlyContinue) }

function Find-Python {
    # 1) the Python launcher, 2) python on PATH (but not the Microsoft Store stub), 3) usual folders
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        try { $candidates += (& py -3 -c "import sys; print(sys.executable)" 2>$null) } catch {}
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*WindowsApps*") { $candidates += $cmd.Source }
    $candidates += Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe", "C:\Python3*\python.exe",
                                "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue | ForEach-Object FullName
    foreach ($p in $candidates) {
        if (-not $p -or -not (Test-Path $p)) { continue }
        $ok = & $p -c "import sys; print(1 if sys.version_info >= (3, 10) else 0)" 2>$null
        if ($ok -eq "1") { return $p }
    }
    return $null
}

function Find-Tesseract {
    $paths = @("$env:ProgramFiles\Tesseract-OCR\tesseract.exe", "${env:ProgramFiles(x86)}\Tesseract-OCR\tesseract.exe",
               "$env:LOCALAPPDATA\Programs\Tesseract-OCR\tesseract.exe")
    foreach ($p in $paths) { if (Test-Path $p) { return $p } }
    $cmd = Get-Command tesseract -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

Clear-Host
Say "==============================================" Cyan
Say "   ShareSafe setup" Cyan
Say "   Hides private info in your screenshots." Cyan
Say "==============================================" Cyan
Say ""

try {
    # ---------- 1. Python ----------
    Say "[1/4] Checking Python..." Yellow
    $py = Find-Python
    if (-not $py) {
        Say "      Python 3.10 or newer was not found."
        if ((Has-Winget) -and (Ask "      Install Python 3.12 now from Microsoft's winget?")) {
            winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
            $py = Find-Python
        }
        if (-not $py) { throw "Python is required. Install it from https://www.python.org/downloads/ and run this setup again." }
    }
    Say "      OK: $py" Green

    # ---------- 2. packages ----------
    Say "[2/4] Installing ShareSafe's Python packages (first time can take a few minutes)..." Yellow
    & $py -m pip install --disable-pip-version-check --quiet --upgrade -r "$Root\requirements-app.txt"
    if ($LASTEXITCODE -ne 0) { throw "Installing the Python packages failed (check your internet connection)." }
    Say "      OK" Green

    # ---------- 3. Tesseract ----------
    Say "[3/4] Checking the Tesseract text-reading engine..." Yellow
    $tess = Find-Tesseract
    if (-not $tess) {
        Say "      Tesseract OCR was not found. ShareSafe needs it to read text in pictures."
        if ((Has-Winget) -and (Ask "      Install Tesseract OCR now from winget?")) {
            winget install -e --id UB-Mannheim.TesseractOCR --accept-package-agreements --accept-source-agreements
            $tess = Find-Tesseract
        }
        if (-not $tess) { throw "Tesseract OCR is required. Install it (https://github.com/UB-Mannheim/tesseract/wiki) and run this setup again." }
    }
    Say "      OK: $tess" Green

    # ---------- 4. set up + start ----------
    Say "[4/4] Setting up shortcuts, right-click menu and start-up, then starting ShareSafe..." Yellow
    & $py "$Root\ShareSafe.pyw" --install
    if ($LASTEXITCODE -ne 0) { throw "Setting up ShareSafe failed. See %LOCALAPPDATA%\ShareSafe\sharesafe.log" }

    Say ""
    Say "Done! ShareSafe is installed and running." Green
    Say ""
    Say " - It sits in the system tray (the small icons next to the clock; click ^ if you do not see it)."
    Say " - Take screenshots as usual (Win+Shift+S). Clean screenshots: nothing happens."
    Say "   Screenshots with private info: ShareSafe opens by itself and helps you hide it."
    Say " - To check a saved picture: right-click it > 'Check with ShareSafe'"
    Say "   (on Windows 11 it is under 'Show more options')."
    Say " - It starts automatically when you turn on your computer."
    Say " - To remove it: run 'Uninstall ShareSafe.bat'."
}
catch {
    Say ""
    Say "Setup stopped: $($_.Exception.Message)" Red
    exit 1
}
