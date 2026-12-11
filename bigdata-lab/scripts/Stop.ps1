. (Join-Path $PSScriptRoot 'Common.ps1')
Push-Location -LiteralPath $script:LabRoot
try {
    $null = Assert-LabEngine
    # stop preserves containers and every named volume. No down -v or prune.
    Invoke-LabCompose -ComposeArgs @('--profile','streaming','--profile','web','stop','--timeout','45')
} finally { Pop-Location }
