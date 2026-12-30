$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $buildPython = if (Test-Path '.venv\Scripts\python.exe') {
        '.venv\Scripts\python.exe'
    } else {
        'python'
    }
    & $buildPython -m PyInstaller --noconfirm --clean --onefile --windowed `
        --name 'Shipping-Reconciliation' `
        --add-data 'data/orders.csv:data' `
        --add-data 'data/shipments.csv:data' shipping_gui.py
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
} finally {
    Pop-Location
}
