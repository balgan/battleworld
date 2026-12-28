# Shared helpers for Battleworld Windows provisioning. Dot-sourced by run.ps1 (stage scripts inherit it) and by
# the wrapper that runs a script under another account. Keep every .ps1 in this tree pure ASCII: Windows
# PowerShell 5.1 reads BOM-less files as ANSI.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Global:BwRoot = 'C:\ProgramData\Battleworld'
$Global:BwBundle = Split-Path -Parent $PSScriptRoot
$Global:BwState = Join-Path $BwRoot 'state'
$Global:BwBin = Join-Path $BwRoot 'bin'
New-Item -ItemType Directory -Force -Path $BwState, $BwBin | Out-Null

function Read-Json($path) { Get-Content -Path $path -Raw -Encoding UTF8 | ConvertFrom-Json }

$Global:BW = Read-Json (Join-Path $BwBundle 'config\host.json')
function Get-RoleConfig { Read-Json (Join-Path $BwBundle 'config\role.json') }

$Global:BwMd = 'http://metadata.google.internal/computeMetadata/v1'
$Global:BwMh = @{ 'Metadata-Flavor' = 'Google' }

function Write-Log($text) { Write-Output ("[{0}] {1}" -f (Get-Date).ToUniversalTime().ToString('HH:mm:ss'), $text) }

# A problem that does not stop provisioning but that the operator should see: logged, and published in the
# "warnings" guest attribute that status.sh and the start.sh summary print next to the host.
function Write-Warn($text) {
    Write-Log "WARNING: $text"
    try {
        $f = Join-Path $BwState 'warnings.txt'
        Add-Content -Path $f -Value ([string]$text).Split("`n")[0].Trim() -Encoding ASCII
        $all = ((Get-Content $f) -join ' | ')
        if ($all.Length -gt 900) { $all = $all.Substring(0, 900) }
        Invoke-RestMethod -Method Put -Uri "$BwMd/instance/guest-attributes/battleworld/warnings" -Headers $BwMh `
            -Body $all -UseBasicParsing | Out-Null
    } catch {}
}

function Set-Status($text) {
    Write-Log "status: $text"
    try {
        Invoke-RestMethod -Method Put -Uri "$BwMd/instance/guest-attributes/battleworld/status" -Headers $BwMh `
            -Body $text -UseBasicParsing | Out-Null
    } catch {}
}

function Test-StageDone($name) { Test-Path (Join-Path $BwState "stage-$name.done") }
function Complete-Stage($name) { New-Item -ItemType File -Force -Path (Join-Path $BwState "stage-$name.done") | Out-Null }
function Add-StageFailure($name) {
    $f = Join-Path $BwState "stage-$name.failures"
    $n = 0
    if (Test-Path $f) { $n = [int](Get-Content $f) }
    $n++
    Set-Content -Path $f -Value $n
    return $n
}
function Request-Reboot { $Global:BwReboot = $true }

# Run a native command without letting its stderr become a terminating error; throws on a non-zero exit code.
function Invoke-Native {
    param([Parameter(Mandatory = $true)][scriptblock]$Command, [switch]$IgnoreExitCode, [switch]$Quiet)
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $global:LASTEXITCODE = 0
    try { $out = & $Command 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $old }
    if ($out -and -not $Quiet) { $out | ForEach-Object { Write-Output "    $_" } }
    if (-not $IgnoreExitCode -and $LASTEXITCODE -ne 0) { throw "command failed with exit code ${LASTEXITCODE}: $Command" }
}

function Get-File($url, $dest) {
    for ($i = 1; $i -le 8; $i++) {
        try { Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing; return } catch {
            Write-Log "download failed (attempt $i): $url : $($_.Exception.Message)"; Start-Sleep -Seconds 20
        }
    }
    throw "could not download $url"
}

function Test-Port($target, $port) {
    try {
        $c = New-Object Net.Sockets.TcpClient
        $r = $c.BeginConnect($target, $port, $null, $null)
        $ok = $r.AsyncWaitHandle.WaitOne(3000) -and $c.Connected
        $c.Close()
        return $ok
    } catch { return $false }
}

function Wait-Port($target, $port, $timeoutSec = 600) {
    $end = (Get-Date).AddSeconds($timeoutSec)
    while ((Get-Date) -lt $end) {
        if (Test-Port $target $port) { return $true }
        Start-Sleep -Seconds 10
    }
    return $false
}

function ConvertTo-Secure($plain) { ConvertTo-SecureString $plain -AsPlainText -Force }
function New-Cred($user, $password) { New-Object System.Management.Automation.PSCredential($user, (ConvertTo-Secure $password)) }
function Get-DomainAdminUser { "$($BW.netbios)\$($BW.domain_admin.username)" }

# Run a script file under another account, for steps that need domain or enterprise admin rights instead of the
# local SYSTEM account the startup script runs as. The password is handed to the Task Scheduler API directly,
# so it never appears on a process command line. Throws when the script fails or times out.
function Invoke-ScriptAs($user, $password, $scriptPath, $timeoutSec = 2400) {
    $name = 'BwProvision-' + [IO.Path]::GetFileNameWithoutExtension($scriptPath)
    $log = Join-Path $BwRoot "$name.log"
    $rc = Join-Path $BwRoot "$name.rc"
    $wrapper = Join-Path $BwRoot "$name.wrapper.ps1"
    Remove-Item $log, $rc -ErrorAction SilentlyContinue
    $lib = Join-Path $BwBundle 'common\lib.ps1'
    @"
try {
    . '$lib'
    & '$scriptPath' *>&1 | Out-File -FilePath '$log' -Encoding utf8
    Set-Content -Path '$rc' -Value 0
} catch {
    (`$_ | Out-String) + `$_.ScriptStackTrace | Out-File -FilePath '$log' -Append -Encoding utf8
    Set-Content -Path '$rc' -Value 1
}
"@ | Set-Content -Path $wrapper -Encoding ascii
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' `
        -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$wrapper`""
    Register-ScheduledTask -TaskName $name -Action $action -User $user -Password $password -RunLevel Highest -Force | Out-Null
    Start-ScheduledTask -TaskName $name
    $end = (Get-Date).AddSeconds($timeoutSec)
    while (-not (Test-Path $rc) -and (Get-Date) -lt $end) { Start-Sleep -Seconds 5 }
    Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
    Remove-Item $wrapper -ErrorAction SilentlyContinue
    if (Test-Path $log) { Get-Content $log | ForEach-Object { Write-Output "    $_" } }
    if (-not (Test-Path $rc)) { throw "task $name did not finish within $timeoutSec seconds" }
    $code = [int](Get-Content $rc)
    Remove-Item $rc, $log -ErrorAction SilentlyContinue
    if ($code -ne 0) { throw "task $name failed (see output above)" }
}

function Add-LocalAdmin($member) {
    Invoke-Native -IgnoreExitCode -Quiet { net.exe localgroup Administrators $member /add }
}

function Set-RegValue($path, $name, $value, $type = 'DWord') {
    if (-not (Test-Path $path)) { New-Item -Path $path -Force | Out-Null }
    New-ItemProperty -Path $path -Name $name -Value $value -PropertyType $type -Force | Out-Null
}

function Get-PrimaryNic { (Get-NetAdapter | Where-Object { $_.Status -eq 'Up' } | Sort-Object ifIndex | Select-Object -First 1).Name }

# The domain controller publishes this record as its very last provisioning step, so members that can resolve
# it know that users, groups and pre-staged computer accounts exist.
function Wait-DomainReady($timeoutMin = 90) {
    $end = (Get-Date).AddMinutes($timeoutMin)
    $name = "$($BW.ready_record).$($BW.ad_domain)"
    while ((Get-Date) -lt $end) {
        try {
            $r = Resolve-DnsName -Name $name -Server $BW.dc_ip -DnsOnly -ErrorAction Stop
            if ($r) { return }
        } catch {}
        Start-Sleep -Seconds 20
    }
    throw "domain controller did not become ready within $timeoutMin minutes"
}

function Copy-Tree($source, $dest) {
    if (-not (Test-Path $source)) { return }
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    Copy-Item -Path (Join-Path $source '*') -Destination $dest -Recurse -Force
}

# Copied files keep their modification time but are "created" now, and every folder is new. Give documents and
# their folders dates that match their content, so a share does not look like it appeared this morning.
function Set-TreeDates($root) {
    if (-not (Test-Path -LiteralPath $root)) { return }
    Get-ChildItem -LiteralPath $root -Recurse -File -Force -ErrorAction SilentlyContinue | ForEach-Object {
        try { $_.CreationTime = $_.LastWriteTime } catch { }
    }
    $dirs = @(Get-ChildItem -LiteralPath $root -Recurse -Directory -Force -ErrorAction SilentlyContinue |
        Sort-Object { $_.FullName.Length } -Descending)
    foreach ($d in $dirs) {
        $times = @(Get-ChildItem -LiteralPath $d.FullName -Force -ErrorAction SilentlyContinue |
            ForEach-Object { $_.LastWriteTime } | Sort-Object)
        if ($times.Count -eq 0) { continue }
        try { $d.CreationTime = $times[0]; $d.LastWriteTime = $times[-1] } catch { }
    }
}

# "Battleworld/Staff/Finance" -> "OU=Finance,OU=Staff,OU=Battleworld,DC=corp,..."
function ConvertTo-OuDn($relative) {
    $parts = @($relative.Split('/'))
    [array]::Reverse($parts)
    (($parts | ForEach-Object { "OU=$_" }) -join ',') + ",$($BW.base_dn)"
}
