param([ValidateSet('Export','Import')][string]$Action = 'Export', [switch]$Streaming, [switch]$Web)
. (Join-Path $PSScriptRoot 'Common.ps1')
Push-Location -LiteralPath $script:LabRoot
try {
    $null = Assert-LabEngine
    $archive = Join-Path $script:LabRoot 'offline-images.tar'
    $manifest = $archive + '.sha256'
    if ($Action -eq 'Export') {
        if ((Test-Path -LiteralPath $archive) -or (Test-Path -LiteralPath $manifest)) { throw 'Archive already exists; preserve it or choose a separate lab copy.' }
        $profiles = @()
        if ($Streaming) { $profiles += @('--profile','streaming') }
        if ($Web) { $profiles += @('--profile','web') }
        $images = @(Invoke-LabCompose -ComposeArgs ($profiles + @('config','--images')) | Sort-Object -Unique)
        $exportImages = @()
        foreach ($image in $images) {
            $tag = $image.Split('@')[0]
            $pinnedId = (Invoke-LabDocker -DockerArgs @('image','inspect','--format','{{.Id}}',$image)) -join ''
            $tagId = (Invoke-LabDocker -DockerArgs @('image','inspect','--format','{{.Id}}',$tag)) -join ''
            if ($tagId -ne $pinnedId) { throw "Tag no longer matches pinned image: $tag" }
            $exportImages += $tag
        }
        Invoke-LabDocker -DockerArgs (@('image','inspect') + $images) | Set-Content -LiteralPath (Join-Path $script:LabRoot 'offline-images.manifest.json') -Encoding utf8
        Invoke-LabDocker -DockerArgs (@('save','-o',$archive) + $exportImages)
        (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash | Set-Content -LiteralPath $manifest -Encoding ascii
    } else {
        if (-not (Test-Path -LiteralPath $archive)) { throw 'Missing offline-images.tar' }
        $expected = (Get-Content -LiteralPath $manifest -Raw).Trim()
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expected) { throw 'Archive checksum mismatch' }
        Invoke-LabDocker -DockerArgs @('load','-i',$archive)
    }
} finally { Pop-Location }
