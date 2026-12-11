param([switch]$Web)
. (Join-Path $PSScriptRoot 'Common.ps1')
Push-Location -LiteralPath $script:LabRoot
try {
    Write-Host "Shell=$($PSVersionTable.PSVersion); OS=$([Environment]::OSVersion); architecture=$env:PROCESSOR_ARCHITECTURE; cwd=$($PWD.Path)"
    Invoke-LabDocker -DockerArgs @('compose','version')
    Invoke-LabCompose -ComposeArgs @('--profile','web','--profile','streaming','config','--quiet')
    $info = Assert-LabEngine
    [pscustomobject]@{LinuxEngine=$info.OSType; CPUs=$info.NCPU; MemoryGiB=[Math]::Round($info.MemTotal/1GB,2)} | Format-List
    Get-PSDrive -Name ([IO.Path]::GetPathRoot($script:LabRoot).Substring(0,1)) | Select-Object Name,Free,Used
    Assert-LabPorts -Web:$Web
    Invoke-LabCompose -ComposeArgs @('--profile','streaming','--profile','web','ps','-a')
    Write-Host 'CHECK PASS. WSL 2 version and classroom administrator/download prerequisites require separate verification.'
} finally { Pop-Location }
