<%@ Page Language="C#" MasterPageFile="~/Site.master" Title="Network Check" ValidateRequest="false" %>
<%@ Import Namespace="System.Diagnostics" %>
<%@ Import Namespace="System.Text" %>
<%@ Import Namespace="System.Threading" %>
<script runat="server">
    protected string Output = "";
    protected string CommandLine = "";
    protected bool HasRun = false;

    protected void Page_Load(object sender, EventArgs e)
    {
        if (!IsPostBack)
        {
            string host = PageUtil.Query(Request, "host");
            if (host.Length > 0)
            {
                txtHost.Text = host;
            }
        }
    }

    protected void btnRun_Click(object sender, EventArgs e)
    {
        string host = txtHost.Text.Trim();
        if (host.Length == 0)
        {
            HasRun = true;
            Output = "Enter a host name or IP address first.";
            return;
        }

        string command;
        switch (ddlTool.SelectedValue)
        {
            case "nslookup":
                command = "nslookup " + host;
                break;
            case "tracert":
                command = "tracert -d -h 10 -w 1000 " + host;
                break;
            default:
                command = "ping -n 2 " + host;
                break;
        }

        CommandLine = command;
        HasRun = true;
        AppLog.Write("tools", "Network check: " + command);
        Output = RunCommand(command);
    }

    private string RunCommand(string command)
    {
        StringBuilder buffer = new StringBuilder();
        try
        {
            ProcessStartInfo info = new ProcessStartInfo();
            info.FileName = "cmd.exe";
            info.Arguments = "/c " + command + " 2>&1";
            info.UseShellExecute = false;
            info.RedirectStandardOutput = true;
            info.CreateNoWindow = true;

            Process proc = new Process();
            proc.StartInfo = info;
            proc.OutputDataReceived += delegate(object source, DataReceivedEventArgs args)
            {
                if (args.Data != null)
                {
                    lock (buffer)
                    {
                        buffer.AppendLine(args.Data);
                    }
                }
            };
            proc.Start();
            proc.BeginOutputReadLine();

            if (proc.WaitForExit(45000))
            {
                // Give the reader a moment to hand over the last lines.
                Thread.Sleep(250);
            }
            else
            {
                try
                {
                    proc.Kill();
                }
                catch (Exception)
                {
                }
                lock (buffer)
                {
                    buffer.AppendLine();
                    buffer.AppendLine("[Stopped after 45 seconds]");
                }
            }
            proc.Close();
        }
        catch (Exception ex)
        {
            lock (buffer)
            {
                buffer.AppendLine("The check could not be run: " + ex.Message);
            }
        }

        lock (buffer)
        {
            return buffer.ToString();
        }
    }
</script>

<asp:Content ID="Main" ContentPlaceHolderID="MainContent" runat="server">

    <div class="page-head">
        <h1>Network Check</h1>
        <p>IT self-service: test whether a server, printer or website can be reached from the intranet server (<%: Environment.MachineName %>).</p>
    </div>

    <div class="panel">
        <div class="panel-body inline-form">
            <span class="form-label">Host name or IP address</span>
            <asp:TextBox ID="txtHost" runat="server" CssClass="input-medium" />
            <asp:DropDownList ID="ddlTool" runat="server">
                <asp:ListItem Value="ping" Text="Ping" />
                <asp:ListItem Value="nslookup" Text="DNS lookup (nslookup)" />
                <asp:ListItem Value="tracert" Text="Trace route (tracert)" />
            </asp:DropDownList>
            <asp:Button ID="btnRun" runat="server" Text="Run check" OnClick="btnRun_Click" />
            <p class="small muted" style="margin-top: 10px;">
                Examples: <code>dc01</code>, <code><%: SiteData.FileServer.TrimStart('\\') %></code>, <code>10.10.20.10</code>.
                A trace route can take up to 45 seconds.
            </p>
        </div>
    </div>

    <% if (HasRun) { %>
    <div class="panel">
        <div class="panel-head">Result</div>
        <div class="panel-body flush">
            <pre class="output"><% if (CommandLine.Length > 0) { %>C:\&gt; <%: CommandLine %>
<% } %><%: Output %></pre>
        </div>
    </div>
    <% } %>

</asp:Content>
