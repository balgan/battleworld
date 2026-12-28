# Runs as the domain Administrator on ca01 (see 10-adcs.ps1).
$role = Get-RoleConfig
$nb = $BW.netbios

Import-Module ADCSDeployment
if (-not (Get-Service CertSvc -ErrorAction SilentlyContinue) -or -not (Test-Path 'HKLM:\SYSTEM\CurrentControlSet\Services\CertSvc\Configuration')) {
    Write-Log "creating enterprise root CA '$($role.ca_name)'"
    Install-AdcsCertificationAuthority -CAType EnterpriseRootCa -CACommonName $role.ca_name `
        -CryptoProviderName 'RSA#Microsoft Software Key Storage Provider' -KeyLength 2048 -HashAlgorithmName SHA256 `
        -ValidityPeriod Years -ValidityPeriodUnits 10 -Force | Out-Null
}
try { Install-AdcsWebEnrollment -Force | Out-Null } catch { Write-Log "web enrollment: $($_.Exception.Message)" }
Start-Service CertSvc

# --- CA-01 (ESC1): a client-authentication template where the requester supplies the subject and every domain
#     user may enroll. Built as a copy of the stock User template.
$rootDse = [adsi]'LDAP://RootDSE'
$configNc = [string]$rootDse.configurationNamingContext
$pks = "CN=Public Key Services,CN=Services,$configNc"
$tplContainer = "CN=Certificate Templates,$pks"
$tpl = $role.template
$tplDn = "CN=$($tpl.name),$tplContainer"

if (-not [adsi]::Exists("LDAP://$tplDn")) {
    $source = [adsi]"LDAP://CN=User,$tplContainer"
    $oidContainer = [adsi]"LDAP://CN=OID,$pks"
    $forestOid = [string]$oidContainer.Properties['msPKI-Cert-Template-OID'].Value
    $rand = New-Object Random
    $part1 = $rand.Next(1000000, 99999999)
    $part2 = $rand.Next(10000000, 99999999)
    $part3 = ([guid]::NewGuid().ToString('N')).ToUpper()
    $templateOid = "$forestOid.$part1.$part2"

    $oidEntry = $oidContainer.Children.Add("CN=$part2.$part3", 'msPKI-Enterprise-Oid')
    $oidEntry.Properties['flags'].Value = 1
    $oidEntry.Properties['displayName'].Value = $tpl.display_name
    $oidEntry.Properties['msPKI-Cert-Template-OID'].Value = $templateOid
    $oidEntry.CommitChanges()

    $container = [adsi]"LDAP://$tplContainer"
    $new = $container.Children.Add("CN=$($tpl.name)", 'pKICertificateTemplate')
    $new.Properties['displayName'].Value = $tpl.display_name
    $new.Properties['flags'].Value = 131642
    $new.Properties['revision'].Value = 100
    $new.Properties['pKIDefaultKeySpec'].Value = 1
    $new.Properties['pKIMaxIssuingDepth'].Value = 0
    $new.Properties['pKICriticalExtensions'].Value = '2.5.29.15'
    $new.Properties['pKIExtendedKeyUsage'].Value = '1.3.6.1.5.5.7.3.2'
    $new.Properties['msPKI-Certificate-Application-Policy'].Value = '1.3.6.1.5.5.7.3.2'
    foreach ($attr in 'pKIKeyUsage', 'pKIExpirationPeriod', 'pKIOverlapPeriod') {
        $new.Properties[$attr].Value = $source.Properties[$attr].Value
    }
    $csps = @($source.Properties['pKIDefaultCSPs'] | ForEach-Object { [string]$_ })
    if ($csps.Count -gt 0) { $new.Properties['pKIDefaultCSPs'].AddRange([object[]]$csps) }
    $new.Properties['msPKI-Cert-Template-OID'].Value = $templateOid
    $new.Properties['msPKI-Template-Schema-Version'].Value = 2
    $new.Properties['msPKI-Template-Minor-Revision'].Value = 4
    $new.Properties['msPKI-RA-Signature'].Value = 0
    $new.Properties['msPKI-Minimal-Key-Size'].Value = 2048
    $new.Properties['msPKI-Enrollment-Flag'].Value = 0
    $new.Properties['msPKI-Private-Key-Flag'].Value = 16
    # 1 = CT_FLAG_ENROLLEE_SUPPLIES_SUBJECT
    $new.Properties['msPKI-Certificate-Name-Flag'].Value = 1
    $new.CommitChanges()
    Write-Log "template $($tpl.name) created"
}
# Read and Enroll for the group. Set through the directory API: dsacls is not installed on a member server.
$tplEntry = [adsi]"LDAP://$tplDn"
$sid = (New-Object Security.Principal.NTAccount("$nb\$($tpl.enroll_group)")).Translate([Security.Principal.SecurityIdentifier])
$enrollRight = [guid]'0e10c968-78fb-11d2-90d4-00c04f79dc55'
$tplEntry.ObjectSecurity.AddAccessRule((New-Object DirectoryServices.ActiveDirectoryAccessRule($sid, 'GenericRead', 'Allow')))
$tplEntry.ObjectSecurity.AddAccessRule((New-Object DirectoryServices.ActiveDirectoryAccessRule($sid, 'ExtendedRight', 'Allow', $enrollRight)))
$tplEntry.CommitChanges()
Write-Log "template $($tpl.name): $($tpl.enroll_group) may enroll"

# Publish the template on the CA. Add-CATemplate only sees a new template once the CA has refreshed its own
# view of the directory (several minutes), so the template is added to the CA's enrollment object directly,
# which is all that cmdlet does in the end.
Import-Module ADCSAdministration
$published = $false
try {
    $enrollment = [adsi]"LDAP://CN=$($role.ca_name),CN=Enrollment Services,$pks"
    $have = @($enrollment.Properties['certificateTemplates'] | ForEach-Object { [string]$_ })
    if ($have -notcontains $tpl.name) {
        [void]$enrollment.Properties['certificateTemplates'].Add([string]$tpl.name)
        $enrollment.CommitChanges()
    }
    $published = $true
    Write-Log "template $($tpl.name) published on $($role.ca_name)"
} catch { Write-Log "direct publish failed, falling back to Add-CATemplate: $($_.Exception.Message)" }
for ($i = 1; $i -le 20 -and -not $published; $i++) {
    try {
        if (-not (Get-CATemplate | Where-Object { $_.Name -eq $tpl.name })) { Add-CATemplate -Name $tpl.name -Force -ErrorAction Stop }
        $published = $true
    } catch {
        Write-Log "publishing template (attempt $i): $($_.Exception.Message)"
        Invoke-Native -IgnoreExitCode -Quiet { certutil.exe -pulse }
        Start-Sleep -Seconds 30
    }
}
if (-not $published) { throw "could not publish template $($tpl.name)" }

# --- CA-02 (ESC6): the CA honours a subject alternative name passed as a request attribute.
Invoke-Native -Quiet { certutil.exe -setreg 'policy\EditFlags' '+EDITF_ATTRIBUTESUBJECTALTNAME2' }
# --- CA-03 (ESC8): web enrollment answers over plain HTTP with NTLM (the default after the role install).
# --- Auditing: every request, issue and configuration change is written to the Security log.
Invoke-Native -Quiet { certutil.exe -setreg 'CA\AuditFilter' 127 }
Restart-Service CertSvc -Force
Write-Log 'certificate authority ready'
