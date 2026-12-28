# iis01: the staff intranet (ASP.NET Web Forms on IIS 10), running as a domain service account.
# Follows apps/intranet/DEPLOY.md. The weaknesses live in the application and its web.config; this script only
# deploys it the way the document describes and leaves those settings alone.
$role = Get-RoleConfig
$sitePath = $role.site_path
$siteName = $role.site_name
$poolName = $role.app_pool.name
$poolUser = $role.tokens.'__SVC_WEB_USER__'
$poolPass = $role.app_pool.password

Write-Log 'installing IIS and ASP.NET 4'
Install-WindowsFeature Web-Server, Web-Default-Doc, Web-Dir-Browsing, Web-Http-Errors, Web-Static-Content, `
    Web-Http-Logging, Web-Filtering, Web-Net-Ext45, Web-Asp-Net45, Web-ISAPI-Ext, Web-ISAPI-Filter, `
    Web-Mgmt-Console, Web-Scripting-Tools | Out-Null
Import-Module WebAdministration

# --- Content.
Copy-Tree (Join-Path $BwBundle 'role\apps\intranet') $sitePath
foreach ($d in 'App_Data', 'Uploads') { New-Item -ItemType Directory -Force -Path (Join-Path $sitePath $d) | Out-Null }

# web.config through the XML DOM: the service account password may contain characters that are special in XML.
$cfgPath = Join-Path $sitePath 'web.config'
$xml = New-Object System.Xml.XmlDocument
$xml.PreserveWhitespace = $true
$xml.Load($cfgPath)
function Set-AppSetting([string]$key, [string]$value) {
    $node = $xml.SelectSingleNode("/configuration/appSettings/add[@key='$key']")
    if ($node) { $node.SetAttribute('value', $value) } else { Write-Log "web.config has no appSetting '$key'" }
}
foreach ($p in $role.app_settings.PSObject.Properties) { Set-AppSetting $p.Name ([string]$p.Value) }
Set-AppSetting 'LdapBindUser' $poolUser
Set-AppSetting 'LdapBindPassword' $role.tokens.'__SVC_WEB_PASSWORD__'
$cs = $xml.SelectSingleNode("/configuration/connectionStrings/add[@name='IntranetDb']")
if ($cs) {
    $cs.SetAttribute('connectionString',
        $cs.GetAttribute('connectionString').Replace('__SVC_SQL_PASSWORD__', [string]$role.tokens.'__SVC_SQL_PASSWORD__'))
}
$xml.Save($cfgPath)

# Leftover copies an administrator forgot in the site root: plain text, never parsed by IIS.
foreach ($rel in 'web.config.bak', 'backup\intranet-settings.txt') {
    $p = Join-Path $sitePath $rel
    if (-not (Test-Path $p)) { continue }
    $t = [IO.File]::ReadAllText($p)
    foreach ($k in $role.tokens.PSObject.Properties) { $t = $t.Replace($k.Name, [string]$k.Value) }
    $t = $t.Replace('DC=corp,DC=battleworld,DC=lan', $BW.base_dn).Replace('corp.battleworld.lan', $BW.ad_domain)
    [IO.File]::WriteAllText($p, $t)
}

# --- Application pool under the domain service account.
Invoke-Native -IgnoreExitCode -Quiet { net.exe localgroup IIS_IUSRS $poolUser /add }
if (-not (Test-Path "IIS:\AppPools\$poolName")) { New-WebAppPool -Name $poolName | Out-Null }
$pool = "IIS:\AppPools\$poolName"
Set-ItemProperty $pool -Name managedRuntimeVersion -Value 'v4.0'
Set-ItemProperty $pool -Name managedPipelineMode -Value 'Integrated'
Set-ItemProperty $pool -Name enable32BitAppOnWin64 -Value $false
Set-ItemProperty $pool -Name processModel -Value @{ userName = $poolUser; password = $poolPass; identityType = 'SpecificUser' }
Set-ItemProperty $pool -Name processModel.loadUserProfile -Value $true
Set-ItemProperty $pool -Name processModel.idleTimeout -Value ([TimeSpan]::Zero)
Set-ItemProperty $pool -Name startMode -Value 'AlwaysRunning'

# --- Site: one site on *:80 with a blank host header, so the alias, the host name and the address all reach it.
Get-Website | Where-Object { $_.Name -ne $siteName } | ForEach-Object { Remove-Website -Name $_.Name }
if (-not (Get-Website | Where-Object { $_.Name -eq $siteName })) {
    # An explicit id: New-Website fails on a server that has no sites left when it has to pick one itself.
    New-Website -Name $siteName -Id 1 -PhysicalPath $sitePath -ApplicationPool $poolName -Port 80 | Out-Null
}
Set-WebConfigurationProperty -PSPath 'MACHINE/WEBROOT/APPHOST' -Location $siteName `
    -Filter 'system.webServer/security/authentication/anonymousAuthentication' -Name enabled -Value $true
# Anonymous requests run as the application pool identity rather than IUSR.
Set-WebConfigurationProperty -PSPath 'MACHINE/WEBROOT/APPHOST' -Location $siteName `
    -Filter 'system.webServer/security/authentication/anonymousAuthentication' -Name userName -Value ''

# Access log with the fields an investigation needs (query string, user agent, referer, sizes, timing).
Set-WebConfigurationProperty -PSPath 'MACHINE/WEBROOT/APPHOST' -Filter 'system.applicationHost/sites/siteDefaults/logFile' `
    -Name logExtFileFlags -Value 'Date,Time,ClientIP,UserName,SiteName,ComputerName,ServerIP,Method,UriStem,UriQuery,HttpStatus,Win32Status,BytesSent,BytesRecv,TimeTaken,ServerPort,UserAgent,Referer,ProtocolVersion,Host,HttpSubStatus'
Set-WebConfigurationProperty -PSPath 'MACHINE/WEBROOT/APPHOST' -Filter 'system.applicationHost/sites/siteDefaults/logFile' `
    -Name localTimeRollover -Value $false

# --- File system rights for the pool identity.
Invoke-Native -Quiet { icacls.exe $sitePath /grant "${poolUser}:(OI)(CI)RX" }
Invoke-Native -Quiet { icacls.exe (Join-Path $sitePath 'App_Data') /grant "${poolUser}:(OI)(CI)M" }
Invoke-Native -Quiet { icacls.exe (Join-Path $sitePath 'Uploads') /grant "${poolUser}:(OI)(CI)M" }

Invoke-Native -IgnoreExitCode -Quiet { iisreset.exe /restart }
Start-Sleep -Seconds 5
try { Start-WebAppPool -Name $poolName -ErrorAction SilentlyContinue } catch {}
try { Start-Website -Name $siteName -ErrorAction SilentlyContinue } catch {}

# --- Checks. A problem here is reported loudly but does not stop the host from being instrumented.
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\aspnet_compiler.exe'
$global:LASTEXITCODE = 0
$old = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$out = & $compiler -v / -p $sitePath -errorstack 2>&1 | ForEach-Object { "$_" }
$compileExit = $LASTEXITCODE
$ErrorActionPreference = $old
if ($compileExit -ne 0) {
    Write-Warn "intranet precompile reported errors (exit $compileExit)"
    $out | Select-Object -First 60 | ForEach-Object { Write-Output "    $_" }
} else {
    Write-Log 'intranet precompile: ok'
}

foreach ($page in 'Status.aspx?format=text', 'Login.aspx') {
    $code = 0
    for ($i = 0; $i -lt 6 -and $code -ne 200; $i++) {
        try { $code = [int](Invoke-WebRequest "http://localhost/$page" -UseBasicParsing -TimeoutSec 120).StatusCode }
        catch {
            $code = -1
            if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
            Start-Sleep -Seconds 10
        }
    }
    if ($code -eq 200) { Write-Log "intranet check: /$page -> 200" }
    else { Write-Warn "intranet check: /$page -> $code" }
}
Write-Log "intranet '$siteName' deployed to $sitePath as $poolUser"
