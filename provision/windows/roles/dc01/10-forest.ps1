# dc01, stage 1: promote to the first domain controller of a new forest.
$role = Get-RoleConfig
Write-Log 'installing AD DS, DNS and group policy management'
Install-WindowsFeature AD-Domain-Services, DNS, GPMC, RSAT-AD-PowerShell, RSAT-DNS-Server -IncludeManagementTools | Out-Null

# The built-in local Administrator becomes the domain Administrator.
Set-LocalUser -Name 'Administrator' -Password (ConvertTo-Secure $BW.domain_admin.password)
Enable-LocalUser -Name 'Administrator'

Import-Module ADDSDeployment
Write-Log "creating forest $($BW.ad_domain)"
Install-ADDSForest -DomainName $BW.ad_domain -DomainNetbiosName $BW.netbios `
    -SafeModeAdministratorPassword (ConvertTo-Secure $role.dsrm_password) `
    -DomainMode 'WinThreshold' -ForestMode 'WinThreshold' -InstallDns `
    -NoRebootOnCompletion -Force -WarningAction SilentlyContinue | Out-Null
Request-Reboot
