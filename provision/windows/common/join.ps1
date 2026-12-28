# Join the Active Directory domain. Waits until the domain controller has finished building the directory.
if ((Get-CimInstance Win32_ComputerSystem).PartOfDomain) { Write-Log 'already joined'; return }

Set-Status 'waiting for the domain controller'
Wait-DomainReady 120

# From here on the domain controller is this host's DNS server (it forwards everything else to GCP).
Set-DnsClientServerAddress -InterfaceAlias (Get-PrimaryNic) -ServerAddresses $BW.dc_ip
Clear-DnsClientCache

Set-Status 'joining the domain'
$cred = New-Cred (Get-DomainAdminUser) $BW.domain_admin.password
$joined = $false
for ($i = 1; $i -le 30 -and -not $joined; $i++) {
    try {
        Add-Computer -DomainName $BW.ad_domain -Credential $cred -Force -ErrorAction Stop | Out-Null
        $joined = $true
    } catch {
        Write-Log "join attempt $i failed: $($_.Exception.Message)"
        Start-Sleep -Seconds 30
    }
}
if (-not $joined) { throw 'could not join the domain' }

# Server Admins administer member servers; IT Admins administer workstations.
$nb = $BW.netbios
if ($BW.role -eq 'workstation') { Add-LocalAdmin "$nb\$($BW.groups.workstation_admins)" }
else { Add-LocalAdmin "$nb\$($BW.groups.server_admins)" }
Request-Reboot
