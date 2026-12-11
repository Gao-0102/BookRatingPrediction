param([switch]$Streaming, [switch]$Web)
. (Join-Path $PSScriptRoot 'Common.ps1')
Push-Location -LiteralPath $script:LabRoot
try {
    $null = Assert-LabEngine
    Assert-LabPorts -Web:$Web
    $profiles = @()
    if ($Streaming) { $profiles += @('--profile','streaming') }
    if ($Web) { $profiles += @('--profile','web') }
    Invoke-LabCompose -ComposeArgs ($profiles + @('up','-d','--no-build','--pull','never','--wait','--wait-timeout','240'))
    Invoke-LabCompose -ComposeArgs ($profiles + @('ps'))
    $ids = @(Invoke-LabDocker -DockerArgs @('ps','-q','--filter',"label=com.docker.compose.project=$script:LabProject"))
    if ($ids.Count) { Invoke-LabDocker -DockerArgs (@('stats','--no-stream','--format','{{.Name}} CPU={{.CPUPerc}} MEM={{.MemUsage}}') + $ids) }
} finally { Pop-Location }
