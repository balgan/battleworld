# Intranet: IIS deployment notes

Everything in this folder except `DEPLOY.md` and `VULNERABILITIES.md` is the site root and is copied as-is to
`C:\inetpub\intranet`. The two Markdown files must **not** be deployed: `VULNERABILITIES.md` is the answer key and
would be readable through the path traversal in `Download.ashx`. (`generator/bundles.py` already skips both names.)

Nothing here has been compiled: the site was written on macOS with no .NET toolchain. Run the precompile check in
section 8 on the first build of the image and treat any output as a bug in this folder.

## 1. Platform assumed

| Item | Value |
|---|---|
| OS | Windows Server 2016 or 2019, domain-joined |
| Web server | IIS 10 |
| Runtime | .NET Framework 4.6.2 or later (in-box on both OS versions), ASP.NET 4.x |
| Compiler | The in-box C# 5 compiler. No Roslyn, no NuGet, no `bin` folder, no build step |
| Site root | `C:\inetpub\intranet` (the site root must be an IIS application root, not a virtual directory under another app) |

## 2. Windows features

```powershell
Install-WindowsFeature `
    Web-Server, Web-Default-Doc, Web-Dir-Browsing, Web-Http-Errors, Web-Static-Content, `
    Web-Http-Logging, Web-Filtering, `
    Web-Net-Ext45, Web-Asp-Net45, Web-ISAPI-Ext, Web-ISAPI-Filter, `
    Web-Mgmt-Console, Web-Scripting-Tools
```

- `Web-Asp-Net45` registers the handler mappings the site relies on (`.aspx`, `.ashx`, `.master` blocking, `trace.axd`).
- `Web-Dir-Browsing` is required: `web.config` turns directory browsing on for `/Uploads/` and vulnerability I01
  expects the listing to work.
- `Web-Filtering` is required: `web.config` sets `requestLimits` and adds a hidden segment.
- `Web-Windows-Auth` is **not** used. Authentication is ASP.NET Forms authentication.
- No SQL Server client, no URL Rewrite, no WebDAV, no third-party modules.

## 3. Application pool

| Setting | Value | Why |
|---|---|---|
| Name | `Intranet` | matches `iis_role()` in the generator |
| `managedRuntimeVersion` | `v4.0` | |
| `managedPipelineMode` | `Integrated` | `trace.axd` and the forms modules are assumed to run in the integrated pipeline |
| `enable32BitAppOnWin64` | `false` (64-bit) | nothing in the site is bitness-specific; 64-bit is the assumption the precompile command in section 8 is written for |
| `processModel.identityType` | `SpecificUser` | |
| `processModel.userName` / `password` | `BATTLEWORLD\svc_web` and its password | LDAP lookups, `PrincipalContext.ValidateCredentials`, and every command run through I01/I03 use this identity |
| `processModel.loadUserProfile` | `true` (the IIS default) | not required by the code; leaves a realistic profile for the service account |
| `processModel.idleTimeout` | `00:00:00` | avoids a 20 to 40 second recompile after the pool idles out |
| `startMode` | `AlwaysRunning` (optional) | same reason |

The domain account needs the right to start a worker process. Add it to the local `IIS_IUSRS` group (grants
"Log on as a batch job" and write access to `Temporary ASP.NET Files`):

```powershell
Import-Module WebAdministration
$poolUser = 'BATTLEWORLD\svc_web'          # role.tokens.__SVC_WEB_USER__
$poolPass = '<svc_web password>'           # role.app_pool.password

Add-LocalGroupMember -Group 'IIS_IUSRS' -Member $poolUser -ErrorAction SilentlyContinue

if (-not (Test-Path IIS:\AppPools\Intranet)) { New-WebAppPool -Name Intranet | Out-Null }
$pool = 'IIS:\AppPools\Intranet'
Set-ItemProperty $pool -Name managedRuntimeVersion          -Value 'v4.0'
Set-ItemProperty $pool -Name managedPipelineMode            -Value 'Integrated'
Set-ItemProperty $pool -Name enable32BitAppOnWin64          -Value $false
Set-ItemProperty $pool -Name processModel.identityType      -Value 'SpecificUser'
Set-ItemProperty $pool -Name processModel.userName          -Value $poolUser
Set-ItemProperty $pool -Name processModel.password          -Value $poolPass
Set-ItemProperty $pool -Name processModel.loadUserProfile   -Value $true
Set-ItemProperty $pool -Name processModel.idleTimeout       -Value ([TimeSpan]::Zero)
```

## 4. Site, binding and authentication

```powershell
$siteName = '<profile.internal.intranet_name>'      # role.site_name
$sitePath = 'C:\inetpub\intranet'

Get-Website -Name 'Default Web Site' -ErrorAction SilentlyContinue | Remove-Website
if (-not (Get-Website -Name $siteName)) {
    # Blank host header on *:80 so http://intranet.<domain>/, http://iis01/ and the IP address all reach it.
    New-Website -Name $siteName -PhysicalPath $sitePath -ApplicationPool Intranet -Port 80 | Out-Null
}

# Anonymous authentication on, served as the application pool identity (not IUSR).
Set-WebConfigurationProperty -PSPath 'MACHINE/WEBROOT/APPHOST' -Location $siteName `
    -Filter 'system.webServer/security/authentication/anonymousAuthentication' -Name enabled  -Value $true
Set-WebConfigurationProperty -PSPath 'MACHINE/WEBROOT/APPHOST' -Location $siteName `
    -Filter 'system.webServer/security/authentication/anonymousAuthentication' -Name userName -Value ''
```

- HTTP only, port 80. The forms cookie is deliberately not `requireSSL`; do not add an HTTPS redirect.
- A DNS alias `intranet.<ad dns domain>` pointing at iis01 is assumed (the generator already creates it).
- Do not enable Windows authentication on the site.

## 5. File system rights

```powershell
icacls $sitePath            /grant "${poolUser}:(OI)(CI)RX" | Out-Null
icacls "$sitePath\App_Data" /grant "${poolUser}:(OI)(CI)M"  | Out-Null
icacls "$sitePath\Uploads"  /grant "${poolUser}:(OI)(CI)M"  | Out-Null
```

| Folder | Right for the pool identity | Used for |
|---|---|---|
| site root (everything) | Read and execute | pages, `web.config`, `web.config.bak`, `backup\` |
| `App_Data\` | **Modify** | `tickets.xml`, `announcements.xml`, `documents.xml` are rewritten; `App_Data\logs\` is created on first use |
| `Uploads\` | **Modify** | document uploads (I01) |

Without Modify on those two folders the site still renders, but raising a ticket, posting an announcement and
uploading a document throw `UnauthorizedAccessException`, and no application log is written.

## 6. Handlers, directory browsing, request filtering

Nothing needs to be changed at server level on a default install. For reference, the site depends on these defaults:

- **Handler mappings**: the stock ASP.NET 4 integrated mappings. There must be no `web.config` inside `Uploads\`
  and no rule that removes script execution there: an uploaded `.aspx` has to run (I01).
- **Directory browsing**: enabled only for `/Uploads/` by a `<location>` block in `web.config`. The
  `system.webServer/directoryBrowse` section must be delegated (`overrideMode=Allow`, the default). If a hardened
  base image locked it: `Set-WebConfiguration //system.webServer/directoryBrowse -PSPath IIS:\ -Metadata overrideMode -Value Allow`.
- **Default document**: `web.config` clears the list and adds `Default.aspx`.
- **Request filtering**: default rules plus two things from `web.config`: a 50 MB `maxAllowedContentLength`, and a
  hidden segment `backup` so that `backup\intranet-settings.txt` is not served directly and is only reachable
  through `Download.ashx` (I02). `App_Data` and `*.config` are hidden by the IIS defaults; `web.config.bak` has no
  MIME mapping, so it also returns 404 when requested directly.
- **Static files are not behind the login.** With the default `managedHandler` precondition on the forms
  authentication modules, `/Content/*`, the `/Uploads/` listing and static files in `/Uploads/` are served without
  a cookie. Pages and handlers (`.aspx`, `.ashx`) need a sign-in, except `Login.aspx`, `Status.aspx` and `trace.axd`.
  Do not set `runAllManagedModulesForAllRequests`.
- **Custom errors / detailed errors**: leave IIS `httpErrors` at its default. ASP.NET shows full error pages to
  remote clients because `customErrors` is `Off` in `web.config`.

## 7. Provisioning steps after the copy

1. **Company data.** Write the public view of the company to `C:\inetpub\intranet\App_Data\site.json` (UTF-8).
   The site reads `company`, `profile` and `employees` from it; a missing file degrades to generic labels and an
   empty directory rather than an error. If `sam` is present on an employee it is used; otherwise the sign-in name
   is derived the same way the generator does it (first initial + surname, `2`, `3`... on collisions, in file
   order). This reproduces all 1,260 accounts across the 20 `build/gentest` instances; adding `sam` to the intranet
   copy of `site.json` would remove the dependency on that convention.
   Do this **before the first request**: the starter announcements and help desk tickets are personalised from
   `site.json` once and then saved.

2. **`web.config` values.** Set these through the XML DOM, not by text replacement: the `svc_web` password can
   contain `&`, which would otherwise make `web.config` malformed and take the whole site down with HTTP 500.19.

   ```powershell
   $cfgPath = Join-Path $sitePath 'web.config'
   $xml = New-Object System.Xml.XmlDocument
   $xml.PreserveWhitespace = $true
   $xml.Load($cfgPath)

   function Set-AppSetting([string]$key, [string]$value) {
       $node = $xml.SelectSingleNode("/configuration/appSettings/add[@key='$key']")
       if ($node) { $node.SetAttribute('value', $value) }
   }
   Set-AppSetting 'DomainName'       $role.app_settings.DomainName        # corp.battleworld.lan
   Set-AppSetting 'DomainNetbios'    $role.app_settings.DomainNetbios     # BATTLEWORLD
   Set-AppSetting 'LdapPath'         $role.app_settings.LdapPath          # LDAP://DC=corp,DC=battleworld,DC=lan
   Set-AppSetting 'FileServer'       $role.app_settings.FileServer        # \\fs01
   Set-AppSetting 'HelpdeskEmail'    $role.app_settings.HelpdeskEmail
   Set-AppSetting 'LdapBindUser'     $role.tokens.'__SVC_WEB_USER__'      # BATTLEWORLD\svc_web
   Set-AppSetting 'LdapBindPassword' $role.tokens.'__SVC_WEB_PASSWORD__'

   $cs = $xml.SelectSingleNode("/configuration/connectionStrings/add[@name='IntranetDb']")
   $cs.SetAttribute('connectionString',
       $cs.GetAttribute('connectionString').Replace('__SVC_SQL_PASSWORD__', $role.tokens.'__SVC_SQL_PASSWORD__'))
   $xml.Save($cfgPath)
   ```

   If `LdapBindUser` is left as the literal token (or empty) the directory search binds as the application pool
   identity instead, so the site still works; the credential would then simply not be in `web.config`.

3. **Leftover files.** `web.config.bak` and `backup\intranet-settings.txt` carry the same three tokens
   (`__SVC_WEB_USER__`, `__SVC_WEB_PASSWORD__`, `__SVC_SQL_PASSWORD__`). Plain text replacement is fine for these,
   since IIS never parses them. Unless they are substituted they show the placeholders and I06 loses its payload.
   Both files also contain the default domain strings (`corp.battleworld.lan`, `DC=corp,DC=battleworld,DC=lan`,
   `BATTLEWORLD`) as literals; replace those too when an instance uses a different AD domain.

   ```powershell
   foreach ($rel in 'web.config.bak', 'backup\intranet-settings.txt') {
       $p = Join-Path $sitePath $rel
       $t = [IO.File]::ReadAllText($p)
       foreach ($k in '__SVC_WEB_USER__', '__SVC_WEB_PASSWORD__', '__SVC_SQL_PASSWORD__') { $t = $t.Replace($k, [string]$role.tokens.$k) }
       [IO.File]::WriteAllText($p, $t)
   }
   ```

4. **Do not change** `machineKey`, `customErrors`, `trace`, `compilation debug`, `httpCookies`, the forms timeout
   or the `<location>` blocks: each is one of the documented weaknesses.

## 8. Checks to run at the end of provisioning

Precompile in place. This compiles `App_Code` and every page and exits non-zero with file and line on the first
error, which is the only compile check this code will ever have had:

```powershell
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\aspnet_compiler.exe" -v / -p $sitePath -errorstack
if ($LASTEXITCODE -ne 0) { throw 'intranet failed to compile' }
```

Then a request-level smoke test (unauthenticated pages, then a sign-in with the local account from
`App_Data\localusers.xml`, then every page):

```powershell
$base = 'http://localhost'
function Get-Hidden($html, $name) { if ($html -match "id=`"$name`" value=`"([^`"]*)`"") { $Matches[1] } else { '' } }

foreach ($p in 'Status.aspx?format=text', 'Login.aspx', 'trace.axd') {
    $r = Invoke-WebRequest "$base/$p" -UseBasicParsing
    "{0,-28} {1}" -f $p, $r.StatusCode
}

$login = Invoke-WebRequest "$base/Login.aspx" -UseBasicParsing -SessionVariable s
$form = @{
    '__VIEWSTATE'          = Get-Hidden $login.Content '__VIEWSTATE'
    '__VIEWSTATEGENERATOR' = Get-Hidden $login.Content '__VIEWSTATEGENERATOR'
    '__EVENTVALIDATION'    = Get-Hidden $login.Content '__EVENTVALIDATION'
    'txtUser'              = 'intranetadmin'
    'txtPassword'          = '<password of the local account, see VULNERABILITIES.md I07>'
    'btnSignIn'            = 'Sign in'
}
Invoke-WebRequest "$base/Login.aspx" -Method Post -Body $form -WebSession $s -UseBasicParsing | Out-Null

foreach ($p in 'Default.aspx', 'Directory.aspx', 'Directory.aspx?q=a', 'Person.aspx?id=1', 'Documents.aspx',
               'Helpdesk.aspx', 'Ticket.aspx?id=1001', 'HelpdeskAdmin.aspx', 'Tools/Network.aspx',
               'Tools/Report.aspx?report=headcount', 'Admin/Announcements.aspx',
               'Download.ashx?file=Expense-Policy.txt', 'Uploads/') {
    try   { $r = Invoke-WebRequest "$base/$p" -WebSession $s -UseBasicParsing; "{0,-40} {1}" -f $p, $r.StatusCode }
    catch { "{0,-40} FAILED {1}" -f $p, $_.Exception.Message }
}
```

Every line should report 200. A compile or runtime error comes back as HTTP 500 with the full ASP.NET error page.
`Directory.aspx?q=a` should list staff with the AD `description` in the Notes column; if it shows the yellow
"directory service did not complete the search" notice, the LDAP bind from iis01 to the domain controller failed.

## 9. Telemetry the site produces

| Source | Location | Notes |
|---|---|---|
| IIS access log | `C:\inetpub\logs\LogFiles\W3SVC<id>\` | W3C. `cs-username` carries the forms-auth user name. Worth enabling `cs(User-Agent)`, `cs(Referer)`, `cs-uri-query`, `sc-bytes`, `cs-bytes`, `time-taken` |
| Application log | `C:\inetpub\intranet\App_Data\logs\intranet-yyyyMMdd.log` | Tab-separated: timestamp, client IP (plus `X-Forwarded-For` if present), user, category, message. Categories: `auth` (every sign-in success and failure with the user name), `directory` (search terms, profile views), `documents` (uploads, downloads with the requested path), `helpdesk`, `tools` (the full command line of every network check), `reports`, `announcements`, `ldap`, `site` |
| ASP.NET trace | `http://<host>/trace.axd` | last 200 requests, in memory only |
| Process creation | Sysmon / Security 4688 on iis01 | `w3wp.exe` spawning `cmd.exe` is the signal for I03 and for anything run from an uploaded page |

## 10. Resetting the site between exercises

Stop the pool, restore `App_Data\announcements.xml`, `App_Data\tickets.xml`, `App_Data\documents.xml` and the
three seeded files in `Uploads\` from the bundle, delete everything else in `Uploads\` and `App_Data\logs\`, start
the pool. `App_Data\site.json`, `web.config` and the two leftover files do not change at runtime.
