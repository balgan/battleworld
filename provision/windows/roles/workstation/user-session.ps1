# Runs in the workstation user's own session at every logon.
# First run: fills the profile (documents, mapped drives, saved credentials, shell history).
# Every run: low-volume background activity that looks like someone working.
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
$stage = 'C:\ProgramData\Battleworld\user'
$cfgPath = Join-Path $stage 'session.json'
$marker = Join-Path $env:LOCALAPPDATA 'Battleworld\profile.done'
$cfg = $null
if (Test-Path $cfgPath) { $cfg = Get-Content $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json }

# Maps whatever is not mapped yet. Called again from the activity loop: the file server can come up after this
# workstation, and a drive that was unreachable at logon stays disconnected otherwise.
function Connect-Drives($drives) {
    foreach ($m in @($drives)) {
        if (-not $m -or (Test-Path "$($m.letter):\")) { continue }
        & net.exe use "$($m.letter):" /delete /y 2>$null | Out-Null
        & net.exe use "$($m.letter):" $m.unc /persistent:yes 2>$null | Out-Null
    }
}

if ($cfg -and -not (Test-Path $marker)) {
    New-Item -ItemType Directory -Force -Path (Split-Path $marker) | Out-Null
    # Documents, desktop and downloads prepared for this person.
    $profileSrc = Join-Path $stage 'profile'
    if (Test-Path $profileSrc) {
        foreach ($d in Get-ChildItem $profileSrc -Directory) {
            $dest = Join-Path $env:USERPROFILE $d.Name
            New-Item -ItemType Directory -Force -Path $dest | Out-Null
            Copy-Item -Path (Join-Path $d.FullName '*') -Destination $dest -Recurse -Force
            # Copies are "created" now; make them as old as their content says.
            Get-ChildItem -LiteralPath $dest -Recurse -File -Force -ErrorAction SilentlyContinue | ForEach-Object {
                try { $_.CreationTime = $_.LastWriteTime } catch { }
            }
        }
    }
    # Mapped drives.
    Connect-Drives $cfg.drives
    # Saved credentials (Credential Manager) and matching .rdp shortcuts on the desktop.
    foreach ($c in $cfg.saved_credentials) {
        & cmdkey.exe "/generic:$($c.target)" "/user:$($c.user)" "/pass:$($c.password)" | Out-Null
        if ($c.rdp_host) {
            $rdp = @("full address:s:$($c.rdp_host)", "username:s:$($c.user)", 'prompt for credentials:i:0',
                'authentication level:i:0', 'screen mode id:i:2', 'redirectclipboard:i:1')
            Set-Content -Path (Join-Path $env:USERPROFILE "Desktop\$($c.rdp_label).rdp") -Value $rdp -Encoding ascii
        }
    }
    # PowerShell history.
    if ($cfg.ps_history) {
        $h = Join-Path $env:APPDATA 'Microsoft\Windows\PowerShell\PSReadLine'
        New-Item -ItemType Directory -Force -Path $h | Out-Null
        Set-Content -Path (Join-Path $h 'ConsoleHost_history.txt') -Value $cfg.ps_history -Encoding ascii
    }
    # Loose notes people keep on their desktop.
    foreach ($n in $cfg.notes) {
        $p = Join-Path $env:USERPROFILE $n.path
        New-Item -ItemType Directory -Force -Path (Split-Path $p) | Out-Null
        Set-Content -Path $p -Value $n.lines -Encoding ascii
    }
    # Keep only what the activity loop needs; the saved-credential passwords do not stay on disk.
    $keep = @{ urls = $cfg.urls; shares = $cfg.shares; drives = $cfg.drives; interval = $cfg.interval }
    $keep | ConvertTo-Json -Depth 5 | Set-Content -Path $cfgPath -Encoding ascii
    Remove-Item $profileSrc -Recurse -Force -ErrorAction SilentlyContinue
    Set-Content -Path $marker -Value (Get-Date).ToString('s')
    $cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json
}
if (-not $cfg) { exit 0 }

# --- Background activity: intranet and web browsing, file share access, the odd directory lookup.
$rand = New-Object Random
$lo = 240; $hi = 900
if ($cfg.interval) { $lo = [int]$cfg.interval[0]; $hi = [int]$cfg.interval[1] }
$ua = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0'
try { [Net.ServicePointManager]::ServerCertificateValidationCallback = { $true } } catch {}
Start-Sleep -Seconds ($rand.Next(60, 240))
while ($true) {
    $hour = (Get-Date).Hour
    try { Connect-Drives $cfg.drives } catch {}
    try {
        switch ($rand.Next(0, 5)) {
            { $_ -le 1 } {
                $urls = @($cfg.urls)
                if ($urls.Count -gt 0) {
                    $u = $urls[$rand.Next(0, $urls.Count)]
                    Invoke-WebRequest -Uri $u -UseDefaultCredentials -UserAgent $ua -UseBasicParsing -TimeoutSec 20 | Out-Null
                }
            }
            2 {
                $shares = @($cfg.shares)
                if ($shares.Count -gt 0) {
                    $s = $shares[$rand.Next(0, $shares.Count)]
                    $files = @(Get-ChildItem -Path $s -Recurse -File -ErrorAction SilentlyContinue | Select-Object -First 200)
                    if ($files.Count -gt 0) {
                        $f = $files[$rand.Next(0, $files.Count)]
                        $fs = [IO.File]::OpenRead($f.FullName)
                        try { $buf = New-Object byte[] 65536; [void]$fs.Read($buf, 0, $buf.Length) } finally { $fs.Dispose() }
                    }
                }
            }
            3 { & whoami.exe /groups | Out-Null; & gpupdate.exe /target:user /wait:0 | Out-Null }
            4 {
                $docs = @(Get-ChildItem (Join-Path $env:USERPROFILE 'Documents') -File -Recurse -ErrorAction SilentlyContinue)
                if ($docs.Count -gt 0) { (Get-Item $docs[$rand.Next(0, $docs.Count)].FullName).LastAccessTime = Get-Date }
            }
        }
    } catch {}
    # Quieter outside office hours.
    $pause = $rand.Next($lo, $hi)
    if ($hour -lt 7 -or $hour -ge 19) { $pause = $pause * 4 }
    Start-Sleep -Seconds $pause
}
