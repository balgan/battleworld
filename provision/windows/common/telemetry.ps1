# Host instrumentation: audit policy, PowerShell logging, Sysmon, Wazuh agent and the evidence shipper.
# Runs after the role is built so that provisioning itself (which handles credentials) is not recorded.
$tools = Join-Path $BwRoot 'tools'
New-Item -ItemType Directory -Force -Path $tools | Out-Null

# --- Advanced audit policy. Re-applied at every boot so that domain policy refreshes cannot thin it out.
$auditScript = Join-Path $BwBin 'bw-audit-policy.cmd'
@'
@echo off
auditpol /set /category:"Account Logon" /success:enable /failure:enable >nul
auditpol /set /category:"Account Management" /success:enable /failure:enable >nul
auditpol /set /category:"Logon/Logoff" /success:enable /failure:enable >nul
auditpol /set /category:"Policy Change" /success:enable /failure:enable >nul
rem Privilege Use stays off: the diagnostics and profile services alone write thousands of 4673 and 4674
rem events an hour on a host with a logged-on user. Special privileges at logon (4672) are in Logon/Logoff.
auditpol /set /category:"Privilege Use" /success:disable /failure:disable >nul
auditpol /set /category:"System" /success:enable /failure:enable >nul
auditpol /set /category:"DS Access" /success:enable /failure:enable >nul
auditpol /set /subcategory:"Process Creation" /success:enable /failure:enable >nul
auditpol /set /subcategory:"Process Termination" /success:enable >nul
auditpol /set /subcategory:"File Share" /success:enable /failure:enable >nul
auditpol /set /subcategory:"Detailed File Share" /success:enable /failure:enable >nul
auditpol /set /subcategory:"File System" /success:enable /failure:enable >nul
auditpol /set /subcategory:"Registry" /success:enable /failure:enable >nul
auditpol /set /subcategory:"SAM" /success:enable /failure:enable >nul
auditpol /set /subcategory:"Kernel Object" /success:enable /failure:enable >nul
auditpol /set /subcategory:"Handle Manipulation" /success:disable /failure:disable >nul
auditpol /set /subcategory:"Certification Services" /success:enable /failure:enable >nul
auditpol /set /subcategory:"Other Object Access Events" /success:enable /failure:enable >nul
auditpol /set /subcategory:"Removable Storage" /success:enable /failure:enable >nul
auditpol /set /subcategory:"Filtering Platform Connection" /success:disable /failure:disable >nul
auditpol /set /subcategory:"Filtering Platform Packet Drop" /success:disable /failure:disable >nul
auditpol /set /subcategory:"RPC Events" /success:enable /failure:enable >nul
auditpol /set /subcategory:"DPAPI Activity" /success:enable /failure:enable >nul
auditpol /set /subcategory:"Plug and Play Events" /success:enable >nul
'@ | Set-Content -Path $auditScript -Encoding ascii
Invoke-Native -IgnoreExitCode -Quiet { cmd.exe /c $auditScript }
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Control\Lsa' 'SCENoApplyLegacyAuditPolicy' 1
Set-RegValue 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System\Audit' 'ProcessCreationIncludeCmdLine_Enabled' 1
$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$auditScript`""
$t = @((New-ScheduledTaskTrigger -AtStartup), (New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Hours 1)))
Register-ScheduledTask -TaskName 'Battleworld Audit Policy' -Action $a -Trigger $t -User 'SYSTEM' -RunLevel Highest -Force | Out-Null

# --- PowerShell: script block logging, module logging and transcription.
$ps = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\PowerShell'
Set-RegValue "$ps\ScriptBlockLogging" 'EnableScriptBlockLogging' 1
Set-RegValue "$ps\ModuleLogging" 'EnableModuleLogging' 1
Set-RegValue "$ps\ModuleLogging\ModuleNames" '*' '*' 'String'
New-Item -ItemType Directory -Force -Path 'C:\PSTranscripts' | Out-Null
Set-RegValue "$ps\Transcription" 'EnableTranscripting' 1
Set-RegValue "$ps\Transcription" 'EnableInvocationHeader' 1
Set-RegValue "$ps\Transcription" 'OutputDirectory' 'C:\PSTranscripts' 'String'

# --- Event log sizes and channels that are off by default.
$sizes = @{
    'Security' = 1073741824; 'System' = 268435456; 'Application' = 268435456
    'Microsoft-Windows-PowerShell/Operational' = 536870912; 'Windows PowerShell' = 268435456
    'Microsoft-Windows-TaskScheduler/Operational' = 134217728
    'Microsoft-Windows-WMI-Activity/Operational' = 134217728
    'Microsoft-Windows-SMBServer/Security' = 134217728
}
foreach ($log in $sizes.Keys) { Invoke-Native -IgnoreExitCode -Quiet { wevtutil.exe sl $log "/ms:$($sizes[$log])" } }
foreach ($log in 'Microsoft-Windows-TaskScheduler/Operational', 'Microsoft-Windows-DNS-Client/Operational',
    'Microsoft-Windows-PrintService/Operational', 'Microsoft-Windows-LSA/Operational',
    'Microsoft-Windows-CAPI2/Operational', 'Microsoft-Windows-DriverFrameworks-UserMode/Operational') {
    Invoke-Native -IgnoreExitCode -Quiet { wevtutil.exe sl $log /e:true }
}
# NTLM auditing (events 8001-8004) for relay and downgrade visibility.
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Control\Lsa\MSV1_0' 'AuditReceivingNTLMTraffic' 2
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Control\Lsa\MSV1_0' 'RestrictSendingNTLMTraffic' 1
if ($BW.role -eq 'dc01') { Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Services\Netlogon\Parameters' 'AuditNTLMInDomain' 7 }

# --- Sysmon.
try {
    $zip = Join-Path $tools 'Sysmon.zip'
    Get-File 'https://download.sysinternals.com/files/Sysmon.zip' $zip
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $dir = Join-Path $tools 'Sysmon'
    if (Test-Path $dir) { Remove-Item $dir -Recurse -Force }
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $dir)
    $config = Join-Path $BwBin 'sysmon-config.xml'
    Copy-Item (Join-Path $BwBundle 'common\sysmon-config.xml') $config -Force
    if (Get-Service Sysmon64 -ErrorAction SilentlyContinue) {
        Invoke-Native { & (Join-Path $dir 'Sysmon64.exe') -accepteula -c $config }
    } else {
        Invoke-Native { & (Join-Path $dir 'Sysmon64.exe') -accepteula -i $config }
    }
    Invoke-Native -IgnoreExitCode -Quiet { wevtutil.exe sl 'Microsoft-Windows-Sysmon/Operational' /ms:1073741824 }
    Write-Log 'Sysmon installed'
} catch { Write-Warn "Sysmon install failed: $($_.Exception.Message)" }

# --- Wazuh agent. Event channels are configured locally so collection works even before the manager is up.
try {
    $msi = Join-Path $tools 'wazuh-agent.msi'
    Get-File "https://packages.wazuh.com/4.x/windows/wazuh-agent-$($BW.wazuh_version)-1.msi" $msi
    $msiArgs = @('/i', "`"$msi`"", '/qn', "WAZUH_MANAGER=$($BW.siem_ip)", "WAZUH_REGISTRATION_SERVER=$($BW.siem_ip)",
        "WAZUH_AGENT_NAME=$($BW.host)")
    if ($BW.wazuh_group) { $msiArgs += "WAZUH_AGENT_GROUP=$($BW.wazuh_group)" }
    $p = Start-Process -FilePath 'msiexec.exe' -ArgumentList $msiArgs -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "msiexec exit code $($p.ExitCode)" }
    $ossec = 'C:\Program Files (x86)\ossec-agent\ossec.conf'
    # The agent's stock configuration drops the Security events this range audits on purpose (5145 share access,
    # 4663 object access, 4656/4660/4670 handle and permission changes). Keep only the pure noise filtered.
    $conf = [System.IO.File]::ReadAllText($ossec)
    # A larger event buffer, set before the first start: resizing it later through the manager's shared
    # configuration can wedge an agent whose buffer is full at that moment.
    $conf = $conf -replace '<queue_size>\d+</queue_size>', '<queue_size>100000</queue_size>'
    $conf = $conf -replace '<events_per_second>\d+</events_per_second>', '<events_per_second>1000</events_per_second>'
    $keep = 'Event/System[EventID != 5156 and EventID != 5158 and EventID != 5447 and EventID != 4658 and ' +
        'EventID != 4690 and EventID != 4703 and EventID != 5152 and EventID != 5157 and EventID != 4689]'
    $pattern = '(?s)(<location>Security</location>\s*<log_format>eventchannel</log_format>\s*<query>).*?(</query>)'
    if ([regex]::IsMatch($conf, $pattern)) {
        $conf = [regex]::Replace($conf, $pattern, ('${1}' + $keep + '${2}'))
    } else {
        Write-Warn 'Wazuh agent: the default Security channel filter was not found, share access events may be missing'
    }
    [System.IO.File]::WriteAllText($ossec, $conf, (New-Object System.Text.UTF8Encoding($false)))
    $extra = Join-Path $BwBundle 'common\wazuh-localfiles.xml'
    if ((Test-Path $extra) -and -not (Select-String -Path $ossec -Pattern 'battleworld-local' -Quiet)) {
        Add-Content -Path $ossec -Value (Get-Content $extra -Raw) -Encoding UTF8
    }
    $roleExtra = Join-Path $BwBundle 'role\wazuh-localfiles.xml'
    if (Test-Path $roleExtra) { Add-Content -Path $ossec -Value (Get-Content $roleExtra -Raw) -Encoding UTF8 }
    Set-Service WazuhSvc -StartupType Automatic
    Start-Service WazuhSvc
    Write-Log 'Wazuh agent installed'
} catch { Write-Warn "Wazuh agent install failed: $($_.Exception.Message)" }

# --- Evidence shipper: event logs and text logs to the instance's evidence bucket every five minutes.
Copy-Item (Join-Path $BwBundle 'common\bw-ship-logs.ps1') (Join-Path $BwBin 'bw-ship-logs.ps1') -Force
$ship = Read-Json (Join-Path $BwBundle 'common\ship.json')
$roleShip = Join-Path $BwBundle 'role\ship.json'
$channels = @($ship.channels)
$files = @($ship.files)
if (Test-Path $roleShip) {
    $r = Read-Json $roleShip
    if ($r.channels) { $channels += @($r.channels) }
    if ($r.files) { $files += @($r.files) }
}
@{ bucket = $BW.evidence_bucket; host = $BW.host; channels = $channels; files = $files } |
    ConvertTo-Json -Depth 5 | Set-Content -Path (Join-Path $BwBin 'ship.json') -Encoding ascii
$shipCmd = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$(Join-Path $BwBin 'bw-ship-logs.ps1')`""
$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $shipCmd
$t = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 5)
$s = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 20) -StartWhenAvailable
Register-ScheduledTask -TaskName 'Battleworld Log Shipping' -Action $a -Trigger $t -Settings $s -User 'SYSTEM' -RunLevel Highest -Force | Out-Null

# The provisioning folder holds state and logs; ordinary users have no business in it.
Invoke-Native -IgnoreExitCode -Quiet { icacls.exe $BwRoot /inheritance:r /grant 'SYSTEM:(OI)(CI)F' 'Administrators:(OI)(CI)F' }
