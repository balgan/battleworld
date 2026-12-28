# fs01: department file shares, an over-shared backups share, and service credentials left where admins put them.
$role = Get-RoleConfig
$nb = $BW.netbios
Install-WindowsFeature FS-FileServer, RSAT-AD-PowerShell | Out-Null

$root = $role.share_root
New-Item -ItemType Directory -Force -Path $root | Out-Null
Copy-Tree (Join-Path $BwBundle 'content\shares') $root
Set-TreeDates $root

function Resolve-Principal($name) {
    switch ($name) {
        'Everyone' { return 'Everyone' }
        'Authenticated Users' { return 'NT AUTHORITY\Authenticated Users' }
        'Domain Users' { return "$nb\Domain Users" }
        'Domain Admins' { return "$nb\Domain Admins" }
        default { return "$nb\$name" }
    }
}

foreach ($s in $role.shares) {
    $path = Join-Path $root $s.folder
    New-Item -ItemType Directory -Force -Path $path | Out-Null
    # NTFS: start clean, then grant by group. Share permissions stay wide open, as they usually are.
    $grants = @('SYSTEM:(OI)(CI)F', 'BUILTIN\Administrators:(OI)(CI)F')
    foreach ($g in @($s.full)) { if ($g) { $grants += "$(Resolve-Principal $g):(OI)(CI)F" } }
    foreach ($g in @($s.change)) { if ($g) { $grants += "$(Resolve-Principal $g):(OI)(CI)M" } }
    foreach ($g in @($s.read)) { if ($g) { $grants += "$(Resolve-Principal $g):(OI)(CI)RX" } }
    $icaclsArgs = @($path, '/inheritance:r', '/grant') + $grants
    Invoke-Native -IgnoreExitCode -Quiet { icacls.exe @icaclsArgs }
    if (-not (Get-SmbShare -Name $s.name -ErrorAction SilentlyContinue)) {
        New-SmbShare -Name $s.name -Path $path -Description $s.description -FullAccess 'Everyone' `
            -FolderEnumerationMode Unrestricted | Out-Null
    }
    # Object access auditing: reads, writes, deletes and permission changes on share content (events 4663, 4670).
    try {
        $acl = Get-Acl -Path $path -Audit
        $rule = New-Object Security.AccessControl.FileSystemAuditRule('Everyone',
            'ReadData, WriteData, AppendData, Delete, DeleteSubdirectoriesAndFiles, ChangePermissions, TakeOwnership',
            'ContainerInherit, ObjectInherit', 'None', 'Success, Failure')
        $acl.AddAuditRule($rule)
        Set-Acl -Path $path -AclObject $acl
    } catch { Write-Log "audit rule on $path : $($_.Exception.Message)" }
}
Write-Log "published $(@($role.shares).Count) shares"

# Loose files outside the shares (sync tool configuration, admin scripts).
foreach ($f in $role.files) {
    New-Item -ItemType Directory -Force -Path (Split-Path $f.path) | Out-Null
    Set-Content -Path $f.path -Value ($f.lines -join "`r`n") -Encoding ascii
    if ($f.readable_by) {
        Invoke-Native -IgnoreExitCode -Quiet { icacls.exe $f.path /grant "$(Resolve-Principal $f.readable_by):R" }
    }
}

# Scheduled jobs that run under service accounts: their passwords sit in the LSA secrets of this server.
foreach ($t in $role.scheduled_tasks) {
    foreach ($g in @($t.local_groups)) { Invoke-Native -IgnoreExitCode -Quiet { net.exe localgroup $g "$nb\$($t.user)" /add } }
    try {
        $action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$($t.command)`""
        $trigger = New-ScheduledTaskTrigger -Daily -At $t.time
        Register-ScheduledTask -TaskName $t.name -Action $action -Trigger $trigger -User "$nb\$($t.user)" `
            -Password $t.password -RunLevel Highest -Force | Out-Null
    } catch { Write-Log "scheduled task $($t.name): $($_.Exception.Message)" }
}

# SMB posture: signing optional, SMB1 left on where the operating system still ships it.
try { Set-SmbServerConfiguration -RequireSecuritySignature $false -EnableSecuritySignature $false -EncryptData $false -Force } catch {}
try { Set-SmbServerConfiguration -AuditSmb1Access $true -Force } catch {}
if ($role.smb1) {
    try { Set-SmbServerConfiguration -EnableSMB1Protocol $true -Force } catch { Write-Log "SMB1: $($_.Exception.Message)" }
}
