$ErrorActionPreference = 'Stop'
$OutputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$script:LabRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
if (-not (Test-Path -LiteralPath (Join-Path $script:LabRoot 'compose.yaml'))) { throw 'compose.yaml missing' }
$script:LabProject = 'bdprac-20261206'
$script:LabLogs = Join-Path $script:LabRoot 'logs'
New-Item -ItemType Directory -Path $script:LabLogs -Force | Out-Null
$script:LogFile = Join-Path $script:LabLogs ('commands-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + $PID + '.log')

function Invoke-LabDocker {
    param([Parameter(Mandatory)][string[]]$DockerArgs)
    $display = 'docker ' + (($DockerArgs | ForEach-Object { '"' + $_ + '"' }) -join ' ')
    Write-Host $display
    Add-Content -LiteralPath $script:LogFile -Encoding utf8 -Value ((Get-Date -Format o) + ' ' + $display)
    $prior = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $stderrFile = Join-Path $script:LabLogs ('stderr-' + [Guid]::NewGuid().ToString('N') + '.tmp')
    try {
        $output = & docker @DockerArgs 2> $stderrFile
        $exitCode = $LASTEXITCODE
        $errorText = if (Test-Path -LiteralPath $stderrFile) { [IO.File]::ReadAllText($stderrFile) } else { '' }
    } finally {
        $ErrorActionPreference = $prior
        if (Test-Path -LiteralPath $stderrFile) { Remove-Item -LiteralPath $stderrFile -Force }
    }
    $output | ForEach-Object { $_.ToString() } | Add-Content -LiteralPath $script:LogFile -Encoding utf8
    if ($errorText) { Add-Content -LiteralPath $script:LogFile -Encoding utf8 -Value ('stderr: ' + $errorText) }
    Add-Content -LiteralPath $script:LogFile -Encoding utf8 -Value "exit=$exitCode"
    if ($exitCode -ne 0) { throw "$display failed (exit $exitCode). $($output -join [Environment]::NewLine) $errorText" }
    return ($output | ForEach-Object { $_.ToString() })
}

function Invoke-LabCompose {
    param([string[]]$ComposeArgs)
    $files = @('-f', (Join-Path $script:LabRoot 'compose.yaml'))
    $hostOverride = Join-Path $script:LabRoot 'compose.host.yaml'
    if (Test-Path -LiteralPath $hostOverride) { $files += @('-f',$hostOverride) }
    Invoke-LabDocker -DockerArgs (@('compose', '--project-directory', $script:LabRoot) + $files + @('-p', $script:LabProject) + $ComposeArgs)
}

function Assert-LabPortFree {
    param([int]$Port)
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
    $listener.Server.ExclusiveAddressUse = $true
    try { $listener.Start() }
    catch { throw "Local port $Port is occupied or reserved. Set the matching port in .env; do not stop the owning application. $($_.Exception.Message)" }
    finally { $listener.Stop() }
}

function Assert-LabEngine {
    $null = Invoke-LabDocker -DockerArgs @('version', '--format', '{{json .Server}}')
    $info = (Invoke-LabDocker -DockerArgs @('info', '--format', '{{json .}}')) -join "`n" | ConvertFrom-Json
    if ($info.OSType -ne 'linux') { throw 'This lab requires a Linux engine. Do not change Docker configuration automatically.' }
    # Refuse a same-name project created from a different directory.
    $ids = @(Invoke-LabDocker -DockerArgs @('ps','-aq','--filter',"label=com.docker.compose.project=$script:LabProject"))
    foreach ($id in $ids) {
        if (-not $id.Trim()) { continue }
        $owner = (Invoke-LabDocker -DockerArgs @('inspect','--format','{{ index .Config.Labels "com.docker.compose.project.working_dir" }}',$id)) -join ''
        if ($owner -and [IO.Path]::GetFullPath($owner) -ne $script:LabRoot) {
            throw "Same-name Compose project belongs to $owner. Refusing to operate on it."
        }
    }
    return $info
}

function Assert-LabPorts {
    param([switch]$Web)
    $config = (Invoke-LabCompose -ComposeArgs @('--profile','web','--profile','streaming','config','--format','json')) -join "`n" | ConvertFrom-Json
    $ownPorts = @()
    $ids = @(Invoke-LabDocker -DockerArgs @('ps','-q','--filter',"label=com.docker.compose.project=$script:LabProject"))
    foreach ($id in $ids) {
        if (-not $id.Trim()) { continue }
        $container = ((Invoke-LabDocker -DockerArgs @('inspect',$id)) -join "`n" | ConvertFrom-Json)[0]
        foreach ($prop in $container.NetworkSettings.Ports.PSObject.Properties) {
            foreach ($binding in $prop.Value) { if ($binding) { $ownPorts += [int]$binding.HostPort } }
        }
    }
    $services = @('namenode','mysql')
    if ($Web) { $services += @('api','frontend') }
    foreach ($service in $services) {
        foreach ($port in $config.services.$service.ports) {
            if ([int]$port.published -notin $ownPorts) { Assert-LabPortFree -Port ([int]$port.published) }
        }
    }
}

function Invoke-LabSpark {
    param([string[]]$JobArgs)
    Invoke-LabCompose -ComposeArgs (@('exec','-T','workspace','/opt/spark/bin/spark-submit','--master','local[2]','--driver-memory','1g','--conf','spark.sql.shuffle.partitions=2') + $JobArgs)
}
