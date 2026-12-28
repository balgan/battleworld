# Battleworld evidence shipper for Windows. Runs every five minutes as SYSTEM (and at shutdown).
# Exports new event-log records per channel as .evtx and appends from text logs, then uploads both to the
# evidence bucket. The VM's service account may only create objects there: every upload gets a unique name.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$root = 'C:\ProgramData\Battleworld'
$cfg = Get-Content (Join-Path $root 'bin\ship.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$statePath = Join-Path $root 'state\ship-state.json'
$work = Join-Path $root 'ship-tmp'
New-Item -ItemType Directory -Force -Path $work | Out-Null

$mutex = New-Object Threading.Mutex($false, 'Global\BattleworldShipLogs')
if (-not $mutex.WaitOne(0)) { exit 0 }
try {
    # Tell start.sh when this host last booted (see loader.ps1; old images do not run the loader on every boot).
    try {
        $bootTime = [int64]((Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds
        Invoke-RestMethod -UseBasicParsing -Method Put -Body ([string]$bootTime) -Headers @{ 'Metadata-Flavor' = 'Google' } `
            -Uri 'http://metadata.google.internal/computeMetadata/v1/instance/guest-attributes/battleworld/boot' | Out-Null
    } catch {}
    $state = @{}
    if (Test-Path $statePath) {
        try { (Get-Content $statePath -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $state[$_.Name] = $_.Value } } catch {}
    }
    $token = $null
    function Get-Token {
        if (-not $script:token) {
            $script:token = (Invoke-RestMethod -UseBasicParsing -Headers @{ 'Metadata-Flavor' = 'Google' } `
                -Uri 'http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token').access_token
        }
        $script:token
    }
    function Send-Object($name, $file) {
        $uri = "https://storage.googleapis.com/upload/storage/v1/b/$($cfg.bucket)/o?uploadType=media&name=" + [uri]::EscapeDataString($name)
        Invoke-RestMethod -UseBasicParsing -Method Post -Uri $uri -InFile $file -ContentType 'application/octet-stream' `
            -Headers @{ Authorization = "Bearer $(Get-Token)" } | Out-Null
    }
    function Compress-File($source, $dest) {
        $in = [IO.File]::Open($source, 'Open', 'Read', 'ReadWrite')
        try {
            $out = [IO.File]::Create($dest)
            try {
                $gz = New-Object IO.Compression.GZipStream($out, [IO.Compression.CompressionMode]::Compress)
                try { $in.CopyTo($gz) } finally { $gz.Dispose() }
            } finally { $out.Dispose() }
        } finally { $in.Dispose() }
    }
    $stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
    $prefix = "hosts/$($cfg.host)"

    # --- Event log channels: export records newer than the last shipped EventRecordID.
    foreach ($channel in $cfg.channels) {
        try {
            $newest = Get-WinEvent -LogName $channel -MaxEvents 1 -ErrorAction Stop
        } catch { continue }
        if (-not $newest) { continue }
        $max = [long]$newest.RecordId
        $key = "evtx:$channel"
        $last = 0L
        if ($state.ContainsKey($key)) { $last = [long]$state[$key] }
        if ($max -lt $last) { $last = 0L }
        if ($max -eq $last) { continue }
        $safe = ($channel -replace '[^A-Za-z0-9._-]', '_')
        $evtx = Join-Path $work "$safe.evtx"
        Remove-Item $evtx -ErrorAction SilentlyContinue
        $query = "*[System[EventRecordID > $last and EventRecordID <= $max]]"
        & wevtutil.exe epl $channel $evtx "/q:$query" /ow:true 2>$null
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path $evtx)) { continue }
        $gz = "$evtx.gz"
        Compress-File $evtx $gz
        try {
            Send-Object "$prefix/evtx/$safe/$stamp-$last-$max.evtx.gz" $gz
            $state[$key] = $max
        } catch { Write-Output "upload failed for ${channel}: $($_.Exception.Message)" }
        Remove-Item $evtx, $gz -ErrorAction SilentlyContinue
    }

    # --- Text logs: ship the bytes appended since the last run.
    foreach ($spec in $cfg.files) {
        $files = @(Get-ChildItem -Path $spec.path -File -Recurse:([bool]$spec.recurse) -ErrorAction SilentlyContinue)
        foreach ($f in $files) {
            $key = "file:$($f.FullName)"
            $offset = 0L
            if ($state.ContainsKey($key)) { $offset = [long]$state[$key] }
            $len = $f.Length
            if ($len -lt $offset) { $offset = 0L }
            if ($len -eq $offset) { continue }
            $chunk = Join-Path $work 'chunk.bin'
            $gz = "$chunk.gz"
            try {
                $in = [IO.File]::Open($f.FullName, 'Open', 'Read', 'ReadWrite')
                try {
                    [void]$in.Seek($offset, 'Begin')
                    $out = [IO.File]::Create($gz)
                    try {
                        $z = New-Object IO.Compression.GZipStream($out, [IO.Compression.CompressionMode]::Compress)
                        try {
                            $buffer = New-Object byte[] 1048576
                            $remaining = $len - $offset
                            while ($remaining -gt 0) {
                                $n = $in.Read($buffer, 0, [int][Math]::Min($buffer.Length, $remaining))
                                if ($n -le 0) { break }
                                $z.Write($buffer, 0, $n)
                                $remaining -= $n
                            }
                        } finally { $z.Dispose() }
                    } finally { $out.Dispose() }
                } finally { $in.Dispose() }
                $rel = ($f.FullName -replace '^[A-Za-z]:\\', '' -replace '\\', '/' -replace '[^A-Za-z0-9._/-]', '_')
                Send-Object "$prefix/logs/$($spec.name)/$rel/$stamp-$offset.gz" $gz
                $state[$key] = $len
            } catch { Write-Output "upload failed for $($f.FullName): $($_.Exception.Message)" }
            Remove-Item $gz -ErrorAction SilentlyContinue
        }
    }
    ($state | ConvertTo-Json -Compress) | Set-Content -Path $statePath -Encoding ascii
} finally {
    $mutex.ReleaseMutex()
}
