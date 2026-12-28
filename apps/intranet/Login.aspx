<%@ Page Language="C#" ValidateRequest="false" %>
<%@ Import Namespace="System.DirectoryServices.AccountManagement" %>
<%@ Import Namespace="System.Web.Security" %>
<script runat="server">
    protected void Page_Load(object sender, EventArgs e)
    {
        litTheme.Text = SiteData.ThemeCss();
        Page.Title = "Sign in - " + SiteData.IntranetName;
    }

    private string NormalizeUserName(string entered)
    {
        string name = entered;
        int slash = name.IndexOf('\\');
        if (slash >= 0)
        {
            name = name.Substring(slash + 1);
        }
        int at = name.IndexOf('@');
        if (at > 0)
        {
            name = name.Substring(0, at);
        }
        return name.Trim();
    }

    private void ShowError(string html)
    {
        litError.Text = html;
        pnlError.Visible = true;
    }

    protected void btnSignIn_Click(object sender, EventArgs e)
    {
        string entered = txtUser.Text.Trim();
        string password = txtPassword.Text;
        if (entered.Length == 0 || password.Length == 0)
        {
            ShowError("Enter your network user name and password.");
            return;
        }

        string userName = NormalizeUserName(entered);
        string domain = SiteData.Setting("DomainName", "");
        bool userKnown = false;
        bool signedIn = false;
        bool domainAnswered = true;
        IntranetUser profile = null;

        try
        {
            PrincipalContext ctx;
            if (domain.Length > 0)
            {
                ctx = new PrincipalContext(ContextType.Domain, domain);
            }
            else
            {
                ctx = new PrincipalContext(ContextType.Domain);
            }
            using (ctx)
            {
                if (ctx.ValidateCredentials(userName, password))
                {
                    userKnown = true;
                    signedIn = true;
                }
                else
                {
                    UserPrincipal found = UserPrincipal.FindByIdentity(ctx, IdentityType.SamAccountName, userName);
                    userKnown = (found != null);
                }
            }
        }
        catch (Exception ex)
        {
            domainAnswered = false;
            AppLog.Write("auth", "Domain " + domain + " did not answer, checking local accounts: " + ex.Message);
        }

        if (signedIn)
        {
            profile = IntranetUser.FromDirectory(userName);
        }
        else
        {
            LocalUser local = LocalUsers.Find(userName);
            if (local != null)
            {
                userKnown = true;
                if (LocalUsers.CheckPassword(local, password))
                {
                    signedIn = true;
                    profile = LocalUsers.ToIntranetUser(local);
                }
            }
        }

        if (signedIn && profile != null)
        {
            AppLog.Write("auth", "Sign-in OK: " + userName + " (" + profile.Source + ")");
            profile.SignIn(Response, chkRemember.Checked);
            Response.Redirect(FormsAuthentication.GetRedirectUrl(userName, chkRemember.Checked));
            return;
        }

        if (!userKnown)
        {
            AppLog.Write("auth", "Sign-in failed: unknown user " + userName);
            if (domainAnswered)
            {
                ShowError("We could not find an account with the user name <strong>" + Server.HtmlEncode(userName) + "</strong>. Use your network user name, for example jsmith.");
            }
            else
            {
                ShowError("The domain could not be contacted and <strong>" + Server.HtmlEncode(userName) + "</strong> is not a local account. Please try again in a few minutes.");
            }
        }
        else
        {
            AppLog.Write("auth", "Sign-in failed: wrong password for " + userName);
            ShowError("The password you entered is incorrect. Check that Caps Lock is off and try again.");
        }
    }
</script>
<!DOCTYPE html>
<html lang="en">
<head runat="server">
    <meta http-equiv="X-UA-Compatible" content="IE=edge" />
    <meta charset="utf-8" />
    <title>Sign in</title>
    <link href="~/Content/site.css" rel="stylesheet" type="text/css" />
    <asp:Literal ID="litTheme" runat="server" />
</head>
<body class="login-page">
<form id="form1" runat="server">

    <div class="login-box">
        <div class="login-head">
            <%= SiteData.LogoSvg(64) %>
            <h1><%: SiteData.IntranetName %></h1>
            <p><%: SiteData.CompanyName %> staff intranet</p>
        </div>
        <div class="login-body">
            <asp:Panel ID="pnlError" runat="server" CssClass="notice notice-error" Visible="false">
                <asp:Literal ID="litError" runat="server" />
            </asp:Panel>
            <div class="form-row">
                <label for="txtUser">User name</label>
                <asp:TextBox ID="txtUser" runat="server" MaxLength="64" autofocus="autofocus" />
            </div>
            <div class="form-row">
                <label for="txtPassword">Password</label>
                <asp:TextBox ID="txtPassword" runat="server" TextMode="Password" />
            </div>
            <div class="form-row remember">
                <asp:CheckBox ID="chkRemember" runat="server" Text=" Keep me signed in on this computer" />
            </div>
            <asp:Button ID="btnSignIn" runat="server" Text="Sign in" OnClick="btnSignIn_Click" />
            <p class="small muted" style="margin-top: 14px;">
                Use your Windows (network) user name and password, the same ones you use to sign in to your computer.
                Forgotten your password? Call the IT help desk; passwords cannot be reset from this page.
            </p>
        </div>
    </div>

    <div class="login-foot">
        &copy; <%= DateTime.Today.Year %> <%: SiteData.LegalName %> &middot; Authorized staff only &middot;
        <a href="Status.aspx">System status</a>
    </div>

</form>
</body>
</html>
