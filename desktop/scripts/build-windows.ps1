$ErrorActionPreference = 'Stop'

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$Program,
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Program failed with exit code $LASTEXITCODE"
    }
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$desktopRoot = Join-Path $repoRoot 'desktop'
$venvRoot = Join-Path $repoRoot '.venv-desktop-build'
$pythonCommand = $null
$pythonPrefix = @()

$launcher = Get-Command -Name 'py' -ErrorAction SilentlyContinue
if ($launcher) {
    & $launcher.Source -3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'
    if ($LASTEXITCODE -eq 0) {
        $pythonCommand = $launcher.Source
        $pythonPrefix = @('-3')
    }
}

if (-not $pythonCommand) {
    $python = Get-Command -Name 'python' -ErrorAction SilentlyContinue
    if (-not $python) {
        throw 'Python 3.11 or newer is required. Install Python and retry.'
    }
    & $python.Source -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'
    if ($LASTEXITCODE -ne 0) {
        throw 'Python 3.11 or newer is required.'
    }
    $pythonCommand = $python.Source
}

foreach ($program in @('node', 'npm', 'cargo', 'rustc')) {
    if (-not (Get-Command -Name $program -ErrorAction SilentlyContinue)) {
        throw "$program is required. Install Node.js 20+ and Rust stable, then retry."
    }
}

if (-not (Test-Path $venvRoot)) {
    Invoke-Checked $pythonCommand ($pythonPrefix + @('-m', 'venv', $venvRoot))
}
$venvPython = Join-Path $venvRoot 'Scripts/python.exe'
Invoke-Checked $venvPython @('-m', 'pip', 'install', '--upgrade', 'pip')

Push-Location $repoRoot
try {
    Invoke-Checked $venvPython @('-m', 'pip', 'install', '-e', '.[web]', 'pyinstaller')
    $previousC2aPython = $env:C2A_PYTHON
    $env:C2A_PYTHON = $venvPython
    Push-Location $desktopRoot
    try {
        Invoke-Checked 'npm' @('ci')
        Invoke-Checked 'npm' @('run', 'tauri', '--', 'build', '--bundles', 'nsis', '--ci')
    }
    finally {
        Pop-Location
        if ($null -eq $previousC2aPython) {
            Remove-Item Env:C2A_PYTHON -ErrorAction SilentlyContinue
        }
        else {
            $env:C2A_PYTHON = $previousC2aPython
        }
    }
}
finally {
    Pop-Location
}

Write-Host "Windows NSIS output: $(Join-Path $desktopRoot 'src-tauri/target/release/bundle/nsis')"
