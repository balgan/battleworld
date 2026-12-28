# Battleworld stage-0 loader (GCE windows-startup-script-ps1). Runs as SYSTEM on every boot.
# Downloads this host's provisioning bundle once, then hands over to the bundle's resumable run.ps1.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$root = 'C:\ProgramData\Battleworld'
$bundle = Join-Path $root 'bundle'
New-Item -ItemType Directory -Force -Path $root, (Join-Path $root 'state') | Out-Null
# Tell start.sh that this boot has happened. Guest attributes survive a stop of the VM: after stop.sh and
# "start.sh <instance-id>" the status still says what it said before the stop, so the boot time is the only
# fresh signal. (The log shipper writes it too: old images do not run this script on every boot.)
try {
    $bootTime = [int64]((Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToUniversalTime() - [datetime]'1970-01-01').TotalSeconds
    Invoke-RestMethod -Method Put -Body ([string]$bootTime) -Headers @{ 'Metadata-Flavor' = 'Google' } -UseBasicParsing `
        -Uri 'http://metadata.google.internal/computeMetadata/v1/instance/guest-attributes/battleworld/boot' | Out-Null
} catch {}
$resumeTask = 'Battleworld Provisioning'
if (Test-Path (Join-Path $root 'state\done')) {
    Unregister-ScheduledTask -TaskName $resumeTask -Confirm:$false -ErrorAction SilentlyContinue
    exit 0
}

# One provisioning run at a time: this script is started by the GCE startup-script runner and by its own task.
$mutex = New-Object Threading.Mutex($false, 'Global\BattleworldProvisioning')
try { if (-not $mutex.WaitOne(0)) { exit 0 } } catch [Threading.AbandonedMutexException] {}

# Resume on its own. Old images do not always start the GCE startup script again after a reboot (seen on
# Server 2016 after the time zone change and domain join), so a copy of this loader is also run by a task:
# shortly after every boot and every few minutes, until provisioning is complete.
try {
    $self = Join-Path $root 'loader.ps1'
    if ($PSCommandPath -and ($PSCommandPath -ne $self)) { Copy-Item -Path $PSCommandPath -Destination $self -Force }
    if ((Test-Path $self) -and -not (Get-ScheduledTask -TaskName $resumeTask -ErrorAction SilentlyContinue)) {
        $action = New-ScheduledTaskAction -Execute 'powershell.exe' `
            -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$self`""
        $boot = New-ScheduledTaskTrigger -AtStartup
        $boot.Delay = 'PT2M'
        # A start time far in the past keeps the repetition running whatever happens to the clock or time zone.
        $every = New-ScheduledTaskTrigger -Once -At ([datetime]'2020-01-01T00:00:00') -RepetitionInterval (New-TimeSpan -Minutes 5)
        $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
            -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
        $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
        Register-ScheduledTask -TaskName $resumeTask -Action $action -Trigger @($boot, $every) -Settings $settings `
            -Principal $principal -Force | Out-Null
    }
} catch { Write-Output "resume task not registered: $($_.Exception.Message)" }

try { Start-Transcript -Path (Join-Path $root 'provision.log') -Append | Out-Null } catch {}
Write-Output "=== loader start $((Get-Date).ToUniversalTime().ToString('s'))Z ==="

$md = 'http://metadata.google.internal/computeMetadata/v1'
$mh = @{ 'Metadata-Flavor' = 'Google' }
function Get-Md($path) { Invoke-RestMethod -Uri "$md/$path" -Headers $mh -UseBasicParsing }
function Set-Status($text) {
    Write-Output "[status] $text"
    try { Invoke-RestMethod -Method Put -Uri "$md/instance/guest-attributes/battleworld/status" -Headers $mh -Body $text -UseBasicParsing | Out-Null } catch {}
}

try {
    $bucket = Get-Md 'instance/attributes/bw-provision-bucket'
    $object = Get-Md 'instance/attributes/bw-bundle-object'
    # The path-style endpoint: older .NET builds (Server 2016 RTM) turn the %2F the JSON API needs back into "/".
    $objectUrl = "https://storage.googleapis.com/$bucket/$object"
    $tagFile = Join-Path $root 'state\bundle-generation'
    # A bundle that was rebuilt and uploaded again (start.sh --resume) replaces the local copy and clears the
    # failure counters, so a host that gave up can be retried with a reset. Completed stages are kept.
    $remoteTag = ''
    for ($i = 0; $i -lt 18 -and -not $remoteTag; $i++) {
        try {
            $token = (Get-Md 'instance/service-accounts/default/token').access_token
            $head = Invoke-WebRequest -Method Head -Uri $objectUrl -Headers @{ Authorization = "Bearer $token" } -UseBasicParsing
            $remoteTag = [string]$head.Headers['x-goog-generation']
            break
        } catch {
            # The bucket answered (bundle removed, access withdrawn after sealing): keep what is on disk.
            if ($_.Exception.Response) { break }
            # No answer: name resolution is not up yet (a domain controller starts its own DNS late in boot).
            Start-Sleep -Seconds 10
        }
    }
    $have = Test-Path (Join-Path $bundle 'run.ps1')
    $localTag = ''
    if (Test-Path $tagFile) { $localTag = [string](Get-Content $tagFile -TotalCount 1) }
    $stale = $have -and $remoteTag -and ($localTag -ne $remoteTag)
    if (-not $have -or $stale) {
        Set-Status 'downloading bundle'
        $zip = Join-Path $root 'bundle.zip'
        $ok = $false
        for ($i = 0; $i -lt 60 -and -not $ok; $i++) {
            try {
                $token = (Get-Md 'instance/service-accounts/default/token').access_token
                Invoke-WebRequest -Uri $objectUrl -Headers @{ Authorization = "Bearer $token" } -OutFile $zip -UseBasicParsing
                $ok = $true
            } catch { Write-Output "bundle download failed: $($_.Exception.Message)"; Start-Sleep -Seconds 10 }
        }
        if (-not $ok) { throw 'could not download bundle' }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        if (Test-Path $bundle) { Remove-Item $bundle -Recurse -Force }
        [System.IO.Compression.ZipFile]::ExtractToDirectory($zip, $bundle)
        Remove-Item $zip -Force
        Set-Content -Path $tagFile -Value $remoteTag -Encoding ASCII
        Get-ChildItem (Join-Path $root 'state') -Filter 'stage-*.failures' -ErrorAction SilentlyContinue | Remove-Item -Force
    }
    & (Join-Path $bundle 'run.ps1')
} catch {
    Set-Status ("failed: " + $_.Exception.Message)
    Write-Output $_.ScriptStackTrace
} finally {
    try { Stop-Transcript | Out-Null } catch {}
}
