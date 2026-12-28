# Base operating system configuration shared by every Windows host.
$legacy = [bool]$BW.keep_unpatched

# --- Local administrator: the same account and password on every member (no LAPS). Not on the DC, where local
#     accounts would turn into domain accounts at promotion.
if ($BW.role -ne 'dc01') {
    $la = $BW.local_admin
    if (-not (Get-LocalUser -Name $la.username -ErrorAction SilentlyContinue)) {
        # No full name at creation: Windows rejects a password that contains a word of the account's full name.
        New-LocalUser -Name $la.username -Password (ConvertTo-Secure $la.password) `
            -Description 'IT break-glass account' -PasswordNeverExpires -AccountNeverExpires | Out-Null
    }
    Add-LocalAdmin $la.username
}

# --- Windows Update: frozen so the host stays at its image patch level.
if ($legacy) {
    Set-RegValue 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' 'NoAutoUpdate' 1
    Set-RegValue 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' 'AUOptions' 1
    Set-RegValue 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate' 'DisableWindowsUpdateAccess' 1
    foreach ($svc in 'wuauserv', 'UsoSvc', 'WaaSMedicSvc') {
        try { Stop-Service $svc -Force -ErrorAction SilentlyContinue; Set-Service $svc -StartupType Disabled -ErrorAction SilentlyContinue } catch {}
    }
    Invoke-Native -IgnoreExitCode -Quiet { schtasks.exe /Change /TN '\Microsoft\Windows\WindowsUpdate\Scheduled Start' /Disable }
    Invoke-Native -IgnoreExitCode -Quiet { schtasks.exe /Change /TN '\Microsoft\Windows\UpdateOrchestrator\Schedule Scan' /Disable }
}

# --- Network exposure: host firewall off (the network is flat), RDP and WinRM on.
Set-NetFirewallProfile -Profile Domain, Private, Public -Enabled False
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server' 'fDenyTSConnections' 0
try { Enable-PSRemoting -Force -SkipNetworkProfileCheck | Out-Null } catch { Write-Log "Enable-PSRemoting: $($_.Exception.Message)" }

# --- Legacy hardening gaps that real estates still carry.
Set-RegValue 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System' 'LocalAccountTokenFilterPolicy' 1
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Control\SecurityProviders\WDigest' 'UseLogonCredential' 1
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Control\Lsa' 'RunAsPPL' 0
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Control\Lsa' 'DisableRestrictedAdmin' 0

# --- Quality of life for anyone who logs on interactively.
# No "why did this computer shut down" prompt at logon after a reset.
Set-RegValue 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Reliability' 'ShutdownReasonOn' 0
Set-RegValue 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Reliability' 'ShutdownReasonUI' 0
Set-RegValue 'HKLM:\SOFTWARE\Microsoft\ServerManager' 'DoNotOpenServerManagerAtLogon' 1
Set-RegValue 'HKLM:\SOFTWARE\Microsoft\Active Setup\Installed Components\{A509B1A7-37EF-4b3f-8CFC-4F3A74704073}' 'IsInstalled' 0
Set-RegValue 'HKLM:\SOFTWARE\Microsoft\Active Setup\Installed Components\{A509B1A8-37EF-4b3f-8CFC-4F3A74704073}' 'IsInstalled' 0
Invoke-Native -IgnoreExitCode -Quiet { tzutil.exe /s $BW.timezone }
Invoke-Native -IgnoreExitCode -Quiet { powercfg.exe /change standby-timeout-ac 0 }

# --- Microsoft Defender mode.
#     on    : default behaviour (blocks and quarantines)
#     audit : detects and logs, takes no action (closest to a detect-only EDR)
#     off   : real-time protection disabled
#     Each setting on its own: the oldest images do not know every parameter, and one refusal must not skip the rest.
function Set-Mp([hashtable]$settings) {
    foreach ($k in $settings.Keys) {
        $one = @{}; $one[$k] = $settings[$k]
        try { Set-MpPreference @one -ErrorAction Stop } catch { Write-Log "Defender: $k not applied: $($_.Exception.Message.Split("`n")[0])" }
    }
}
if (Get-Command Set-MpPreference -ErrorAction SilentlyContinue) {
    # MAPSReporting 0 = off, SubmitSamplesConsent 2 = never send. Threat actions: 9 = no action (detect and log only).
    switch ($BW.defender) {
        'audit' {
            Set-Mp @{ DisableRealtimeMonitoring = $false; MAPSReporting = 0; SubmitSamplesConsent = 2
                LowThreatDefaultAction = 9; ModerateThreatDefaultAction = 9; HighThreatDefaultAction = 9
                SevereThreatDefaultAction = 9; UnknownThreatDefaultAction = 9
                PUAProtection = 2; EnableNetworkProtection = 2 }
        }
        'off' {
            Set-Mp @{ DisableRealtimeMonitoring = $true; DisableBehaviorMonitoring = $true; DisableIOAVProtection = $true
                DisableScriptScanning = $true; MAPSReporting = 0; SubmitSamplesConsent = 2 }
            Set-RegValue 'HKLM:\SOFTWARE\Policies\Microsoft\Windows Defender' 'DisableAntiSpyware' 1
        }
        default {
            Set-Mp @{ DisableRealtimeMonitoring = $false; SubmitSamplesConsent = 2 }
        }
    }
    # Provisioning files are not interesting to the scanner and slow it down.
    try { Add-MpPreference -ExclusionPath $BwRoot -ErrorAction Stop } catch {}
    Write-Log "Defender mode: $($BW.defender)"
} else {
    Write-Log 'Defender is not installed on this image'
}

# --- Computer name. GCE derives it from the instance name; the company uses short role names.
if ($env:COMPUTERNAME -ne $BW.computer_name) {
    Write-Log "renaming $env:COMPUTERNAME to $($BW.computer_name)"
    Rename-Computer -NewName $BW.computer_name -Force | Out-Null
    Request-Reboot
}
