<%@ Page Language="C#" MasterPageFile="~/Site.master" Title="Ticket" ValidateRequest="false" %>
<%@ Import Namespace="System.Collections.Generic" %>
<script runat="server">
    protected Ticket CurrentTicket;
    protected int TicketId = 0;

    protected void Page_Load(object sender, EventArgs e)
    {
        TicketId = StoreUtil.ParseInt(Request.QueryString["id"], 0);
        CurrentTicket = TicketStore.Find(TicketId);
        pnlComment.Visible = (CurrentTicket != null);
        if (CurrentTicket != null)
        {
            Page.Title = "Ticket #" + CurrentTicket.Id;
        }
    }

    protected void btnComment_Click(object sender, EventArgs e)
    {
        string text = txtComment.Text.Trim();
        if (CurrentTicket == null || text.Length == 0)
        {
            return;
        }
        IntranetUser me = IntranetUser.CurrentOrGuest;
        TicketStore.AddReply(CurrentTicket.Id, me.DisplayName, text, "");
        AppLog.Write("helpdesk", "Comment added to ticket " + CurrentTicket.Id);
        Response.Redirect("Ticket.aspx?id=" + CurrentTicket.Id);
    }
</script>

<asp:Content ID="Main" ContentPlaceHolderID="MainContent" runat="server">

    <div class="breadcrumb"><a href="Helpdesk.aspx">IT Help Desk</a> &raquo; Ticket</div>

    <% if (CurrentTicket == null) { %>

    <div class="notice notice-warn">
        Ticket #<%= TicketId %> does not exist. Go back to <a href="Helpdesk.aspx">your tickets</a>.
    </div>

    <% } else { %>

    <div class="page-head">
        <h1>#<%= CurrentTicket.Id %> &nbsp;<%: CurrentTicket.Subject %></h1>
        <p>
            <span class="<%= PageUtil.StatusCss(CurrentTicket.Status) %>"><%: CurrentTicket.Status %></span>
            <span class="<%= PageUtil.UrgencyCss(CurrentTicket.Urgency) %>"><%: CurrentTicket.Urgency %></span>
            <span class="tag"><%: CurrentTicket.Category %></span>
        </p>
    </div>

    <div class="col-main">

        <div class="panel">
            <div class="panel-head"><%: CurrentTicket.OwnerName %> <span class="muted">wrote on <%: PageUtil.When(CurrentTicket.Created) %></span></div>
            <div class="panel-body"><%= PageUtil.TextToHtml(CurrentTicket.Description) %></div>
        </div>

        <% foreach (TicketReply reply in CurrentTicket.Replies) { %>
        <div class="panel">
            <div class="panel-head"><%: reply.By %> <span class="muted">replied on <%: PageUtil.When(reply.At) %></span></div>
            <div class="panel-body"><%= PageUtil.TextToHtml(reply.Text) %></div>
        </div>
        <% } %>

    </div>

    <div class="col-side">
        <div class="panel">
            <div class="panel-head">Details</div>
            <div class="panel-body">
                <table class="detail">
                    <tr><th style="width: 100px;">Raised by</th><td><%: CurrentTicket.OwnerName %></td></tr>
                    <tr><th>User name</th><td><%: CurrentTicket.Owner %></td></tr>
                    <tr><th>Email</th><td><%: CurrentTicket.OwnerEmail %></td></tr>
                    <tr><th>Department</th><td><%: CurrentTicket.Department %></td></tr>
                    <tr><th>Raised</th><td><%: PageUtil.When(CurrentTicket.Created) %></td></tr>
                    <tr><th>Replies</th><td><%= CurrentTicket.Replies.Count %></td></tr>
                </table>
            </div>
        </div>
    </div>

    <% } %>

    <div class="clear"></div>

    <asp:Panel ID="pnlComment" runat="server" CssClass="panel">
        <div class="panel-head">Add a comment</div>
        <div class="panel-body">
            <div class="form-row">
                <asp:TextBox ID="txtComment" runat="server" TextMode="MultiLine" Rows="4" />
            </div>
            <asp:Button ID="btnComment" runat="server" Text="Add comment" OnClick="btnComment_Click" />
        </div>
    </asp:Panel>

</asp:Content>
