param([switch]$Streaming, [switch]$Restart)
. (Join-Path $PSScriptRoot 'Common.ps1')
Push-Location -LiteralPath $script:LabRoot
try {
    $null = Assert-LabEngine
    Invoke-LabCompose -ComposeArgs @('exec','-T','namenode','/opt/hadoop/bin/hdfs','dfs','-mkdir','-p','/lab')
    Invoke-LabCompose -ComposeArgs @('exec','-T','namenode','/opt/hadoop/bin/hdfs','dfs','-put','-f','file:///lab/data/订单 中文.csv','/lab/订单 中文.csv')
    $actual = (Invoke-LabCompose -ComposeArgs @('exec','-T','namenode','/opt/hadoop/bin/hdfs','dfs','-cat','/lab/订单 中文.csv')) -join "`n"
    $expected = [IO.File]::ReadAllText((Join-Path $script:LabRoot 'data/订单 中文.csv')).Replace("`r`n","`n").TrimEnd("`n")
    if ($actual.TrimEnd("`n") -ne $expected) { throw 'HDFS Chinese CSV round trip mismatch' }
    Invoke-LabSpark -JobArgs @('/lab/app/batch.py')
    Invoke-LabCompose -ComposeArgs @('exec','-T','workspace','python3','/lab/app/check.py','batch')
    $runId = $null
    if ($Streaming) {
        $runId = 'smoke-' + [Guid]::NewGuid().ToString('N')
        $runId | Set-Content -LiteralPath (Join-Path $script:LabLogs 'last-stream-run.txt') -Encoding ascii
        Invoke-LabCompose -ComposeArgs @('--profile','streaming','exec','-T','kafka','/opt/kafka/bin/kafka-topics.sh','--bootstrap-server','kafka:9092','--create','--topic',$runId,'--partitions','1','--replication-factor','1')
        Invoke-LabCompose -ComposeArgs @('exec','-T','workspace','python3','/lab/app/events.py','produce',$runId)
        Invoke-LabCompose -ComposeArgs @('exec','-T','workspace','python3','/lab/app/events.py','consume',$runId)
        Invoke-LabSpark -JobArgs @('/lab/app/stream.py',$runId)
        Invoke-LabCompose -ComposeArgs @('exec','-T','workspace','python3','/lab/app/check.py','stream',$runId)
        # Same checkpoint: offsets and aggregate state must not double count.
        Invoke-LabSpark -JobArgs @('/lab/app/stream.py',$runId)
        Invoke-LabCompose -ComposeArgs @('exec','-T','workspace','python3','/lab/app/check.py','stream',$runId)
    }
    if ($Restart) {
        $services = @('namenode','datanode','mysql','workspace')
        if ($Streaming) { $services += 'kafka' }
        $profiles = @()
        if ($Streaming) { $profiles = @('--profile','streaming') }
        Invoke-LabCompose -ComposeArgs ($profiles + @('stop','--timeout','45') + $services)
        Invoke-LabCompose -ComposeArgs ($profiles + @('up','-d','--no-build','--pull','never','--wait','--wait-timeout','240') + $services)
        $persisted = (Invoke-LabCompose -ComposeArgs @('exec','-T','namenode','/opt/hadoop/bin/hdfs','dfs','-cat','/lab/订单 中文.csv')) -join "`n"
        if ($persisted.TrimEnd("`n") -ne $expected) { throw 'HDFS persistence mismatch' }
        # Check existing DB rows before rerunning any processing.
        Invoke-LabCompose -ComposeArgs @('exec','-T','workspace','python3','/lab/app/check.py','batch')
        if ($Streaming) {
            Invoke-LabCompose -ComposeArgs @('exec','-T','workspace','python3','/lab/app/events.py','consume',$runId)
            Invoke-LabCompose -ComposeArgs @('exec','-T','workspace','python3','/lab/app/check.py','stream',$runId)
            Invoke-LabSpark -JobArgs @('/lab/app/stream.py',$runId)
            Invoke-LabCompose -ComposeArgs @('exec','-T','workspace','python3','/lab/app/check.py','stream',$runId)
        }
    }
    Write-Host 'SMOKE PASS. Actual MySQL rows were checked above; keep this command log.'
} finally { Pop-Location }
