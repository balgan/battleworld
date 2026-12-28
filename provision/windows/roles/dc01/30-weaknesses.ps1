# dc01, stage 3: the deliberate directory misconfigurations (see docs/VULNERABILITIES.md, AD-xx).
$role = Get-RoleConfig
Import-Module ActiveDirectory
$dn = $BW.base_dn
$nb = $BW.netbios
$domain = $BW.ad_domain
$acl = $role.acl

# AD-05: the directory sync account can replicate secrets (DCSync).
Invoke-Native -Quiet { dsacls.exe $dn /G "$nb\$($acl.dcsync_account):CA;Replicating Directory Changes" }
Invoke-Native -Quiet { dsacls.exe $dn /G "$nb\$($acl.dcsync_account):CA;Replicating Directory Changes All" }

# AD-06: the help desk can reset the password of every account under the staff OU, IT staff included.
$staffDn = ConvertTo-OuDn $acl.staff_ou
Invoke-Native -Quiet { dsacls.exe $staffDn /I:S /G "$nb\$($acl.helpdesk_group):CA;Reset Password;user" }
Invoke-Native -Quiet { dsacls.exe $staffDn /I:S /G "$nb\$($acl.helpdesk_group):WP;pwdLastSet;user" }
Invoke-Native -Quiet { dsacls.exe $staffDn /I:S /G "$nb\$($acl.helpdesk_group):WP;lockoutTime;user" }

# AD-07: workstation admins own the group that administers every member server.
$serverAdmins = (Get-ADGroup -Identity $acl.server_admins_group).DistinguishedName
Invoke-Native -Quiet { dsacls.exe $serverAdmins /G "$nb\$($acl.workstation_admins_group):GA" }

# AD-08: group policy preferences file with a decryptable local administrator password (MS14-025).
function Get-GppCpassword($plain) {
    $key = [byte[]](0x4e, 0x99, 0x06, 0xe8, 0xfc, 0xb6, 0x6c, 0xc9, 0xfa, 0xf4, 0x93, 0x10, 0x62, 0x0f, 0xfe, 0xe8,
        0xf4, 0x96, 0xe8, 0x06, 0xcc, 0x05, 0x79, 0x90, 0x20, 0x9b, 0x09, 0xa4, 0x33, 0xb6, 0x6c, 0x1b)
    $aes = New-Object System.Security.Cryptography.AesCryptoServiceProvider
    $aes.Mode = 'CBC'; $aes.Padding = 'PKCS7'; $aes.Key = $key; $aes.IV = New-Object byte[] 16
    $bytes = [Text.Encoding]::Unicode.GetBytes($plain)
    $enc = $aes.CreateEncryptor().TransformFinalBlock($bytes, 0, $bytes.Length)
    [Convert]::ToBase64String($enc).TrimEnd('=')
}
try {
    Import-Module GroupPolicy
    $gpp = $role.gpp
    $gpo = Get-GPO -Name $gpp.gpo_name -ErrorAction SilentlyContinue
    if (-not $gpo) { $gpo = New-GPO -Name $gpp.gpo_name -Comment 'Sets the local administrator account on workstations and servers' }
    foreach ($target in $gpp.link_ous) {
        try { New-GPLink -Guid $gpo.Id -Target (ConvertTo-OuDn $target) -ErrorAction Stop | Out-Null } catch {}
    }
    $dir = "C:\Windows\SYSVOL\sysvol\$domain\Policies\{$($gpo.Id)}\Machine\Preferences\Groups"
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    $cpassword = Get-GppCpassword $gpp.password
    $xml = @"
<?xml version="1.0" encoding="utf-8"?>
<Groups clsid="{3125E937-EB16-4b4c-9934-544FC6D24D26}"><User clsid="{DF5F1855-51E5-4d24-8B1A-D9BDE98BA1D1}" name="$($gpp.username)" image="2" changed="$($gpp.changed)" uid="{$([guid]::NewGuid().ToString().ToUpper())}"><Properties action="U" newName="" fullName="IT Local Admin" description="IT break-glass account" cpassword="$cpassword" changeLogon="0" noChange="0" neverExpires="1" acctDisabled="0" subAuthority="" userName="$($gpp.username)"/></User><Group clsid="{6D4A79E4-529C-4481-ABD0-F5BD7EA93BA7}" name="Administrators (built-in)" image="2" changed="$($gpp.changed)" uid="{$([guid]::NewGuid().ToString().ToUpper())}"><Properties action="U" newName="" description="" deleteAllUsers="0" deleteAllGroups="0" removeAccounts="0" groupSid="S-1-5-32-544" groupName="Administrators (built-in)"><Members><Member name="$($gpp.username)" action="ADD" sid=""/></Members></Properties></Group></Groups>
"@
    Set-Content -Path (Join-Path $dir 'Groups.xml') -Value $xml -Encoding UTF8
    Write-Log "GPO '$($gpp.gpo_name)' created with a preferences password"
} catch { Write-Warn "GPP weakness skipped: $($_.Exception.Message)" }

# AD-09: logon script in NETLOGON that maps drives with a hard-coded service account.
$scripts = "C:\Windows\SYSVOL\sysvol\$domain\scripts"
foreach ($f in $role.netlogon_files) {
    Set-Content -Path (Join-Path $scripts $f.name) -Value ($f.lines -join "`r`n") -Encoding ascii
}

# AD-10: anonymous (null session) enumeration of users and groups.
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Control\Lsa' 'RestrictAnonymous' 0
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Control\Lsa' 'RestrictAnonymousSAM' 0
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Control\Lsa' 'EveryoneIncludesAnonymous' 1
Invoke-Native -IgnoreExitCode -Quiet { net.exe localgroup 'Pre-Windows 2000 Compatible Access' 'ANONYMOUS LOGON' /add }

# AD-11: LDAP signing and channel binding are not enforced, and the print spooler runs on the DC (coercion).
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Services\NTDS\Parameters' 'LDAPServerIntegrity' 1
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Services\NTDS\Parameters' 'LdapEnforceChannelBinding' 0
Set-Service Spooler -StartupType Automatic
Start-Service Spooler -ErrorAction SilentlyContinue

# --- Instrumentation that only exists on a DC: DNS query log and directory service access auditing.
try {
    New-Item -ItemType Directory -Force -Path 'C:\DNSLogs' | Out-Null
    Set-DnsServerDiagnostics -Queries $true -Answers $true -Notifications $false -Update $true -QuestionTransactions $true `
        -UnmatchedResponse $false -SendPackets $true -ReceivePackets $true -TcpPackets $true -UdpPackets $true `
        -FullPackets $false -EnableLoggingToFile $true -LogFilePath 'C:\DNSLogs\dns.log' -MaxMBFileSize 500000000
} catch { Write-Log "DNS query logging: $($_.Exception.Message)" }
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Services\NTDS\Diagnostics' '16 LDAP Interface Events' 2
Set-RegValue 'HKLM:\SYSTEM\CurrentControlSet\Services\NTDS\Parameters' 'Expensive Search Results Threshold' 1
Invoke-Native -IgnoreExitCode -Quiet { wevtutil.exe sl 'Directory Service' /ms:268435456 }

# --- Last step: publish the record that tells member servers the directory is complete.
$ready = $role.ready_record
try {
    Add-DnsServerResourceRecordCName -ZoneName $domain -Name $ready.name -HostNameAlias $ready.cname -ErrorAction Stop
} catch { Write-Log "ready record: $($_.Exception.Message)" }
Write-Log 'domain controller ready for members'
