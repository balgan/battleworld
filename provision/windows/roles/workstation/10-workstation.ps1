# Workstation: an employee's daily machine. Auto-logon keeps a real session (and its credentials) alive,
# and a logon task populates the profile and then behaves like someone doing their job.
$role = Get-RoleConfig
$nb = $BW.netbios
$user = $role.user

# Staff may use Remote Desktop from anywhere on the network; some people are local admins of their own machine.
Invoke-Native -IgnoreExitCode -Quiet { net.exe localgroup 'Remote Desktop Users' "$nb\Domain Users" /add }
if ($role.user_is_local_admin) { Add-LocalAdmin "$nb\$($user.sam)" }

# WS-01: auto-logon with the password stored in clear text in the registry.
$winlogon = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
Set-RegValue $winlogon 'AutoAdminLogon' '1' 'String'
Set-RegValue $winlogon 'DefaultDomainName' $nb 'String'
Set-RegValue $winlogon 'DefaultUserName' $user.sam 'String'
Set-RegValue $winlogon 'DefaultPassword' $user.password 'String'
Set-RegValue $winlogon 'ForceAutoLogon' '1' 'String'
Set-RegValue 'HKLM:\SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services' 'fSingleSessionPerUser' 0
Set-RegValue 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System' 'DisableLockWorkstation' 1
Invoke-Native -IgnoreExitCode -Quiet { powercfg.exe /change monitor-timeout-ac 0 }

# Profile content and behaviour, applied by the user's own logon task.
$stage = Join-Path $BwRoot 'user'
New-Item -ItemType Directory -Force -Path $stage | Out-Null
Copy-Tree (Join-Path $BwBundle 'content\profile') (Join-Path $stage 'profile')
Copy-Item (Join-Path $BwBundle 'role\user-session.ps1') (Join-Path $BwBin 'user-session.ps1') -Force
$role.session | ConvertTo-Json -Depth 8 | Set-Content -Path (Join-Path $stage 'session.json') -Encoding ascii
# The staging folder is readable by the workstation's user only (besides administrators).
Invoke-Native -IgnoreExitCode -Quiet { icacls.exe $stage /inheritance:r /grant 'SYSTEM:(OI)(CI)F' 'Administrators:(OI)(CI)F' "$nb\$($user.sam):(OI)(CI)M" }
Invoke-Native -IgnoreExitCode -Quiet { icacls.exe $BwBin /grant "$nb\$($user.sam):(OI)(CI)RX" }
Invoke-Native -IgnoreExitCode -Quiet { icacls.exe $BwRoot /grant "$nb\$($user.sam):RX" }

$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$(Join-Path $BwBin 'user-session.ps1')`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$nb\$($user.sam)"
$principal = New-ScheduledTaskPrincipal -UserId "$nb\$($user.sam)" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'Battleworld Desktop Session' -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Force | Out-Null
Request-Reboot
