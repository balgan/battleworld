# dc01, stage 2: DNS, organisational units, users, groups, service accounts and pre-staged computers.
$role = Get-RoleConfig
Import-Module ActiveDirectory

# --- DNS: this server resolves the domain, GCP resolves everything else. Set before anything looks for a
#     domain controller: the address handed out by DHCP knows nothing about the new domain.
Set-DnsClientServerAddress -InterfaceAlias (Get-PrimaryNic) -ServerAddresses '127.0.0.1'

# The first boot of a new domain controller takes several minutes before the directory answers.
Write-Log 'waiting for Active Directory web services'
$deadline = (Get-Date).AddMinutes(30)
$tick = 0
while ($true) {
    try { Get-ADDomain -ErrorAction Stop | Out-Null; break } catch {
        if ((Get-Date) -gt $deadline) { throw 'Active Directory did not come up after promotion' }
        if (($tick++ % 8) -eq 7) {
            $svc = (Get-Service NTDS, ADWS, DNS, Netlogon -ErrorAction SilentlyContinue | ForEach-Object { "$($_.Name)=$($_.Status)" }) -join ' '
            Write-Log "still waiting ($svc)"
        }
        Start-Sleep -Seconds 15
    }
}
$dn = $BW.base_dn
$domain = $BW.ad_domain

try { Set-DnsServerForwarder -IPAddress '169.254.169.254' -UseRootHint $false } catch { Write-Log "forwarder: $($_.Exception.Message)" }
try { Add-DnsServerPrimaryZone -NetworkId '10.10.0.0/16' -ReplicationScope 'Forest' -ErrorAction Stop } catch {}
foreach ($rec in $role.dns_records) {
    if (Get-DnsServerResourceRecord -ZoneName $domain -Name $rec.name -ErrorAction SilentlyContinue) { continue }
    try {
        if ($rec.cname) {
            Add-DnsServerResourceRecordCName -ZoneName $domain -Name $rec.name -HostNameAlias $rec.cname -ErrorAction Stop
        } else {
            Add-DnsServerResourceRecordA -ZoneName $domain -Name $rec.name -IPv4Address $rec.ip -CreatePtr -ErrorAction Stop
        }
    } catch { Write-Log "dns record $($rec.name): $($_.Exception.Message)" }
}

# --- Password policy: short passwords, no complexity, no lockout.
$pp = $role.password_policy
Set-ADDefaultDomainPasswordPolicy -Identity $domain -ComplexityEnabled $false -MinPasswordLength $pp.min_length `
    -LockoutThreshold 0 -PasswordHistoryCount 0 -MaxPasswordAge ([TimeSpan]::Zero) -MinPasswordAge ([TimeSpan]::Zero) `
    -ReversibleEncryptionEnabled $false

# --- Organisational units. Paths in role.json are relative, top level first: "Battleworld/Staff/Finance".
$ouCache = @{}
function Resolve-Ou($relative) {
    if ($ouCache.ContainsKey($relative)) { return $ouCache[$relative] }
    $parent = $dn
    foreach ($part in $relative.Split('/')) {
        $path = "OU=$part,$parent"
        if (-not [adsi]::Exists("LDAP://$path")) {
            New-ADOrganizationalUnit -Name $part -Path $parent -ProtectedFromAccidentalDeletion $false
        }
        $parent = $path
    }
    $ouCache[$relative] = $parent
    return $parent
}
foreach ($ou in $role.ous) { [void](Resolve-Ou $ou) }

# --- Accounts.
function New-BwAccount($u) {
    $exists = [bool](Get-ADUser -Filter "SamAccountName -eq '$($u.sam)'")
    $p = @{
        Name = $u.cn; SamAccountName = $u.sam; UserPrincipalName = $u.upn; DisplayName = $u.name
        Path = (Resolve-Ou $u.ou); AccountPassword = (ConvertTo-Secure $u.password)
        Enabled = [bool]$u.enabled; PasswordNeverExpires = [bool]$u.never_expires; ChangePasswordAtLogon = $false
    }
    $optional = @{
        GivenName = $u.first; Surname = $u.last; EmailAddress = $u.email; Title = $u.title; Department = $u.department
        Company = $u.company; OfficePhone = $u.phone; MobilePhone = $u.mobile; Office = $u.office
        EmployeeID = $u.employee_no; Description = $u.description; City = $u.city; State = $u.state
    }
    foreach ($k in $optional.Keys) { if ($optional[$k]) { $p[$k] = [string]$optional[$k] } }
    if (-not $exists) {
        try { New-ADUser @p } catch {
            # Two people with the same display name in one OU: make the common name unique.
            $p.Name = "$($u.cn) ($($u.sam))"
            New-ADUser @p
        }
    }
    # One at a time: the cmdlet only accepts plain strings here, not a typed array.
    foreach ($spn in @($u.spns)) { if ($spn) { Set-ADUser -Identity $u.sam -ServicePrincipalNames @{ Add = [string]$spn } } }
    if ($u.no_preauth) { Set-ADAccountControl -Identity $u.sam -DoesNotRequirePreAuth $true }
}
$count = 0
foreach ($u in $role.users) { New-BwAccount $u; $count++ }
Write-Log "created $count accounts"
foreach ($u in $role.users) {
    if ($u.manager) { try { Set-ADUser -Identity $u.sam -Manager $u.manager } catch {} }
}

# --- Groups and memberships.
foreach ($g in $role.groups) {
    if (-not $g.builtin -and -not (Get-ADGroup -Filter "SamAccountName -eq '$($g.sam)'")) {
        New-ADGroup -Name $g.name -SamAccountName $g.sam -GroupScope Global -GroupCategory Security `
            -Path (Resolve-Ou $g.ou) -Description $g.description
    }
    $members = [string[]]@($g.members | Where-Object { $_ })
    if ($members.Count -gt 0) {
        try { Add-ADGroupMember -Identity $g.sam -Members $members } catch { Write-Log "group $($g.sam): $($_.Exception.Message)" }
    }
}
Write-Log "created $(@($role.groups).Count) groups"

# --- Pre-staged computer accounts, so members land in the right OU with the right delegation settings.
foreach ($c in $role.computers) {
    $existing = Get-ADComputer -Filter "Name -eq '$($c.name)'"
    if (-not $existing) {
        New-ADComputer -Name $c.name -SamAccountName "$($c.name)$" -DNSHostName "$($c.name.ToLower()).$domain" `
            -Path (Resolve-Ou $c.ou) -Description $c.description -Enabled $true
    } else {
        try { Move-ADObject -Identity $existing.DistinguishedName -TargetPath (Resolve-Ou $c.ou) } catch {}
    }
    if ($c.unconstrained_delegation) { Set-ADComputer -Identity $c.name -TrustedForDelegation $true }
}
Move-ADObject -Identity (Get-ADComputer $env:COMPUTERNAME).DistinguishedName -TargetPath "OU=Domain Controllers,$dn" -ErrorAction SilentlyContinue
Write-Log 'directory populated'
