<%@ Page Language="C#" %>
<%@ Import Namespace="System.Web.Security" %>
<script runat="server">
    protected void Page_Load(object sender, EventArgs e)
    {
        AppLog.Write("auth", "Sign-out");
        FormsAuthentication.SignOut();
        Session.Abandon();
        Response.Redirect("~/Login.aspx");
    }
</script>
