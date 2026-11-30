[CmdletBinding()]
param(
    [ValidateSet('Replay', 'Live')]
    [string]$Mode = 'Replay',
    [string]$Python
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
if (-not $Python) {
    $VenvPython = Join-Path $ProjectRoot '.venv/Scripts/python.exe'
    $Python = if (Test-Path -LiteralPath $VenvPython) { $VenvPython } else { 'python' }
} elseif (Test-Path -LiteralPath $Python) {
    $Python = (Resolve-Path -LiteralPath $Python).Path
}

function Invoke-Rex([string[]]$Arguments) {
    & $Python -m rex_ai @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "REX-AI command failed with exit code $LASTEXITCODE."
    }
}

Push-Location -LiteralPath $ProjectRoot
try {
    if (-not (Test-Path -LiteralPath 'runs/.governance.sqlite3')) {
        Invoke-Rex -Arguments @('governance', 'init')
    }
    $DemoId = [Guid]::NewGuid().ToString('N').Substring(0, 12)
    Invoke-Rex -Arguments @('bench', 'run', '--seed', '42', '--learned', '--output', "runs/demo-bench-$DemoId")
    if ($Mode -eq 'Live') {
        Invoke-Rex -Arguments @('--output', "runs/demo-shipping-$DemoId")
    }
} finally {
    Pop-Location
}
