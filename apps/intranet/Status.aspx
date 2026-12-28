<%@ Page Language="C#" EnableViewState="false" ValidateRequest="false" %>
<%@ Import Namespace="System.Collections.Generic" %>
<%@ Import Namespace="System.Data.SqlClient" %>
<%@ Import Namespace="System.Diagnostics" %>
<%@ Import Namespace="System.Net" %>
<%@ Import Namespace="System.Net.Sockets" %>
<%@ Import Namespace="System.Security.Principal" %>
<%@ Import Namespace="System.Text" %>
<script runat="server">
    // Each row is: section, label, value, state ("", "ok" or "bad").
    protected List<string[]> Lines = new List<string[]>();
    protected bool AllOk = true;

    private void AddLine(string section, string label, string value)
    {
        Lines.Add(new string[] { section, label, value == null ? "" : value, "" });
    }

    private void AddCheck(string section, string label, bool ok, string detail)
    {
        if (!ok)
        {
            AllOk = false;
        }
        Lines.Add(new string[] { section, label, (ok ? "OK" : "FAILED") + (string.IsNullOrEmpty(detail) ? "" : " - " + detail), ok ? "ok" : "bad" });
    }

    private bool PortOpen(string host, int port, out string detail)
    {
        detail = "";
        if (string.IsNullOrEmpty(host))
        {
            detail = "not configured";
            return false;
        }
        try
        {
            string address = "";
            try
            {
                IPAddress[] found = Dns.GetHostAddresses(host);
                if (found.Length > 0)
                {
                    address = found[0].ToString();
                }
            }
            catch (Exception)
            {
                detail = host + " does not resolve";
                return false;
            }

            using (TcpClient client = new TcpClient())
            {
                IAsyncResult pending = client.BeginConnect(host, port, null, null);
                if (!pending.AsyncWaitHandle.WaitOne(2000))
                {
                    detail = host + " (" + address + ") did not answer on port " + port + " within 2 seconds";
                    return false;
                }
                client.EndConnect(pending);
                detail = host + " (" + address + ") answering on port " + port;
                return true;
            }
        }
        catch (Exception ex)
        {
            detail = host + ": " + ex.Message;
            return false;
        }
    }

    private string RegistryValue(string key, string name)
    {
        try
        {
            Microsoft.Win32.RegistryKey k = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(key);
            if (k == null)
            {
                return "";
            }
            object v = k.GetValue(name);
            k.Close();
            if (v == null)
            {
                return "";
            }
            return Convert.ToString(v);
        }
        catch (Exception)
        {
            return "";
        }
    }

    private string Duration(TimeSpan span)
    {
        return ((int)span.TotalDays).ToString() + " days " + span.Hours.ToString() + " hours " + span.Minutes.ToString() + " minutes";
    }

    protected void Page_Load(object sender, EventArgs e)
    {
        litTheme.Text = SiteData.ThemeCss();
        Page.Title = "System status - " + SiteData.IntranetName;

        // ---- server ----
        AddLine("Server", "Server name", Environment.MachineName);
        string product = RegistryValue("SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion", "ProductName");
        string build = RegistryValue("SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion", "CurrentBuild");
        string revision = RegistryValue("SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion", "UBR");
        AddLine("Server", "Operating system", (product + " build " + build + (revision.Length > 0 ? "." + revision : "")).Trim() + " (" + Environment.OSVersion.VersionString + ")");
        AddLine("Server", "Web server", Request.ServerVariables["SERVER_SOFTWARE"]);
        AddLine("Server", ".NET runtime", Environment.Version.ToString() + " (Framework " + RegistryValue("SOFTWARE\\Microsoft\\NET Framework Setup\\NDP\\v4\\Full", "Version") + ", release " + RegistryValue("SOFTWARE\\Microsoft\\NET Framework Setup\\NDP\\v4\\Full", "Release") + ")");
        AddLine("Server", "Site folder", Server.MapPath("~/"));

        try
        {
            StringBuilder ips = new StringBuilder();
            IPAddress[] local = Dns.GetHostAddresses(Dns.GetHostName());
            for (int i = 0; i < local.Length; i++)
            {
                if (local[i].AddressFamily == AddressFamily.InterNetwork)
                {
                    if (ips.Length > 0)
                    {
                        ips.Append(", ");
                    }
                    ips.Append(local[i].ToString());
                }
            }
            AddLine("Server", "IP address", ips.ToString());
        }
        catch (Exception)
        {
            AddLine("Server", "IP address", "unknown");
        }

        try
        {
            // The high-resolution counter starts at boot, so its reading is the time the server has been up.
            double secondsUp = (double)Stopwatch.GetTimestamp() / (double)Stopwatch.Frequency;
            AddLine("Server", "Server uptime", Duration(TimeSpan.FromSeconds(secondsUp)));
        }
        catch (Exception)
        {
            AddLine("Server", "Server uptime", "unknown");
        }

        // ---- application ----
        AddLine("Application", "Application pool identity", WindowsIdentity.GetCurrent().Name);
        try
        {
            Process worker = Process.GetCurrentProcess();
            AddLine("Application", "Worker process", worker.ProcessName + " (PID " + worker.Id + "), started " + worker.StartTime.ToString("yyyy-MM-dd HH:mm:ss"));
            AddLine("Application", "Application uptime", Duration(DateTime.Now - worker.StartTime));
        }
        catch (Exception)
        {
            AddLine("Application", "Worker process", "unknown");
        }
        AddLine("Application", "Staff records loaded", SiteData.Employees.Count.ToString());
        AddLine("Application", "Debug build", HttpContext.Current.IsDebuggingEnabled ? "Yes" : "No");

        // ---- directory ----
        string domain = SiteData.Setting("DomainName", "");
        string joined = "";
        try
        {
            joined = System.Net.NetworkInformation.IPGlobalProperties.GetIPGlobalProperties().DomainName;
        }
        catch (Exception)
        {
            joined = "";
        }
        AddLine("Directory", "Domain", domain + " (" + SiteData.Setting("DomainNetbios", "") + ")");
        AddLine("Directory", "Server is joined to", joined.Length > 0 ? joined : "not joined to a domain");
        AddLine("Directory", "LDAP path", AdDirectory.LdapPath);
        AddLine("Directory", "LDAP bind account", AdDirectory.BindUser.Length > 0 ? AdDirectory.BindUser : "application pool identity");

        string detail;
        bool dcOk = PortOpen(domain, 389, out detail);
        AddCheck("Directory", "Domain controller (LDAP)", dcOk, detail);
        bool kdcOk = PortOpen(domain, 88, out detail);
        AddCheck("Directory", "Domain controller (Kerberos)", kdcOk, detail);

        // ---- file server ----
        string fileServer = SiteData.FileServer;
        string fileHost = fileServer.TrimStart('\\');
        AddLine("File server", "File server", fileServer);
        bool fsOk = PortOpen(fileHost, 445, out detail);
        AddCheck("File server", "File sharing (SMB)", fsOk, detail);

        // ---- database ----
        try
        {
            System.Configuration.ConnectionStringSettings cs = System.Web.Configuration.WebConfigurationManager.ConnectionStrings["IntranetDb"];
            if (cs != null)
            {
                SqlConnectionStringBuilder sql = new SqlConnectionStringBuilder(cs.ConnectionString);
                AddLine("Database", "SQL Server", sql.DataSource);
                AddLine("Database", "Database", sql.InitialCatalog);
                AddLine("Database", "Login", sql.UserID);

                string sqlHost = sql.DataSource;
                int sqlPort = 1433;
                int comma = sqlHost.IndexOf(',');
                if (comma > 0)
                {
                    int parsed;
                    if (int.TryParse(sqlHost.Substring(comma + 1).Trim(), out parsed))
                    {
                        sqlPort = parsed;
                    }
                    sqlHost = sqlHost.Substring(0, comma);
                }
                int slash = sqlHost.IndexOf('\\');
                if (slash > 0)
                {
                    sqlHost = sqlHost.Substring(0, slash);
                }
                bool sqlOk = PortOpen(sqlHost.Trim(), sqlPort, out detail);
                AddCheck("Database", "SQL Server port", sqlOk, detail);
            }
        }
        catch (Exception ex)
        {
            AddLine("Database", "SQL Server", "connection string could not be read: " + ex.Message);
        }

        AddLine("Checked", "Checked at", DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"));

        // Plain text for the monitoring poller: Status.aspx?format=text
        if (string.Equals(Request.QueryString["format"], "text", StringComparison.OrdinalIgnoreCase))
        {
            StringBuilder text = new StringBuilder();
            text.AppendLine("overall: " + (AllOk ? "OK" : "DEGRADED"));
            for (int i = 0; i < Lines.Count; i++)
            {
                text.AppendLine(Lines[i][1] + ": " + Lines[i][2]);
            }
            Response.Clear();
            Response.ContentType = "text/plain";
            Response.Write(text.ToString());
            Response.End();
        }
    }
</script>
<!DOCTYPE html>
<html lang="en">
<head runat="server">
    <meta http-equiv="X-UA-Compatible" content="IE=edge" />
    <meta charset="utf-8" />
    <title>System status</title>
    <link href="~/Content/site.css" rel="stylesheet" type="text/css" />
    <asp:Literal ID="litTheme" runat="server" />
</head>
<body>
<form id="form1" runat="server">

    <div class="masthead">
        <div class="wrap">
            <a class="brand" href="Default.aspx">
                <span class="brand-logo"><%= SiteData.LogoSvg(48) %></span>
                <span class="brand-text">
                    <span class="brand-name"><%: SiteData.IntranetName %></span>
                    <span class="brand-sub">System status</span>
                </span>
            </a>
            <div class="clear"></div>
        </div>
    </div>

    <div class="wrap content">

        <% if (AllOk) { %>
        <div class="notice notice-ok">All checks passed. The intranet and the services it depends on are available.</div>
        <% } else { %>
        <div class="notice notice-error">One or more checks failed. IT has been made aware; please do not raise a separate ticket unless you are asked to.</div>
        <% } %>

        <div class="panel">
            <div class="panel-head">Status of <%: Environment.MachineName %></div>
            <div class="panel-body flush">
                <table class="grid">
                    <tr>
                        <th style="width: 130px;">Area</th>
                        <th style="width: 240px;">Check</th>
                        <th>Result</th>
                    </tr>
                    <% foreach (string[] line in Lines) { %>
                    <tr>
                        <td class="muted"><%: line[0] %></td>
                        <td><%: line[1] %></td>
                        <td><% if (line[3] == "ok") { %><span class="status-ok"><%: line[2] %></span><% } else if (line[3] == "bad") { %><span class="status-bad"><%: line[2] %></span><% } else { %><%: line[2] %><% } %></td>
                    </tr>
                    <% } %>
                </table>
            </div>
        </div>

        <p class="small muted">
            This page refreshes its checks every time it is loaded. Monitoring can read it as plain text at <code>Status.aspx?format=text</code>.
            Back to the <a href="Default.aspx">intranet home page</a>.
        </p>

    </div>

</form>
</body>
</html>
