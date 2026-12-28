# ca01: enterprise root CA with web enrollment and a deliberately dangerous certificate template.
Write-Log 'installing AD CS'
Install-WindowsFeature ADCS-Cert-Authority, ADCS-Web-Enrollment, RSAT-ADCS, RSAT-AD-PowerShell, Web-Mgmt-Console -IncludeManagementTools | Out-Null
# Installing an enterprise CA and editing templates needs Enterprise Admin rights; SYSTEM on a member has none.
Invoke-ScriptAs (Get-DomainAdminUser) $BW.domain_admin.password (Join-Path $BwBundle 'role\adcs-config.ps1')
