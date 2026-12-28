<%@ Page Language="C#" MasterPageFile="~/Site.master" Title="Ticket Queue" ValidateRequest="false" %>
<%@ Import Namespace="System.Collections.Generic" %>
<script runat="server">
    protected List<Ticket> Queue = new List<Ticket>();
    protected Ticket Selected;
    protected string StatusFilter = "";
    protected string Notice = "";
    protected int OpenCount = 0;

    protected void Page_Init(object sender, EventArgs e)
    {
        for (int i = 0; i < TicketStore.Statuses.Length; i++)
        {
            ddlStatus.Items.Add(new ListItem(TicketStore.Statuses[i]));
        }
    }

    protected void Page_Load(object sender, EventArgs e)
    {
        StatusFilter = PageUtil.Query(Request, "status");

        int id = StoreUtil.ParseInt(Request.QueryString["id"], 0);
        if (id > 0)
        {
            Selected = TicketStore.Find(id);
        }
        if (Selected != null && !IsPostBack && ddlStatus.Items.FindByValue(Selected.Status) != null)
        {
            ddlStatus.SelectedValue = Selected.Status;
        }
        pnlReply.Visible = (Selected != null);

        if (PageUtil.Query(Request, "saved") == "1")
        {
            Notice = "The ticket has been updated.";
        }
    }

    protected void btnReply_Click(object sender, EventArgs e)
    {
        if (Selected == null)
        {
            return;
        }
        IntranetUser me = IntranetUser.CurrentOrGuest;
        string text = txtReply.Text.Trim();
        TicketStore.AddReply(Selected.Id, me.DisplayName, text, ddlStatus.SelectedValue);
        AppLog.Write("helpdesk", "Ticket " + Selected.Id + " updated, status " + ddlStatus.SelectedValue);
        Response.Redirect("HelpdeskAdmin.aspx?id=" + Selected.Id + "&saved=1");
    }

    protected void Page_PreRender(object sender, EventArgs e)
    {
        Queue = TicketStore.All();
        for (int i = 0; i < Queue.Count; i++)
        {
            if (Queue[i].IsOpen)
            {
                OpenCount++;
            }
        }
    }

    protected bool Shown(Ticket t)
    {
        if (StatusFilter.Length == 0)
        {
            return true;
        }
        if (StatusFilter == "active")
        {
            return t.IsOpen;
        }
        return string.Equals(t.Status, StatusFilter, StringComparison.OrdinalIgnoreCase);
    }
</script>

<asp:Content ID="Main" ContentPlaceHolderID="MainContent" runat="server">

    <div class="page-head">
        <h1>Ticket Queue</h1>
        <p>All help desk tickets. <%= OpenCount %> still need attention.</p>
    </div>

    <% if (Notice.Length > 0) { %>
    <div class="notice notice-ok"><%: Notice %></div>
    <% } %>

    <% if (Selected != null) { %>
    <div class="panel">
        <div class="panel-head">
            #<%= Selected.Id %> &nbsp;<%= Selected.Subject %>
            <a class="more" href="HelpdeskAdmin.aspx">Close</a>
        </div>
        <div class="panel-body">
            <p class="small muted">
                Raised by <%= Selected.OwnerName %> (<%: Selected.Owner %>, <%: Selected.Department %>) on <%: PageUtil.When(Selected.Created) %>
                &middot; <%: Selected.Category %> &middot; <%: Selected.Urgency %> &middot; <%: Selected.Status %>
            </p>
            <div class="ticket-text"><%= Selected.Description.Replace("\n", "<br />") %></div>
            <% foreach (TicketReply reply in Selected.Replies) { %>
            <hr />
            <p class="small muted"><%: reply.By %> on <%: PageUtil.When(reply.At) %></p>
            <div class="ticket-text"><%= reply.Text.Replace("\n", "<br />") %></div>
            <% } %>
        </div>
    </div>
    <% } %>

    <asp:Panel ID="pnlReply" runat="server" CssClass="panel">
        <div class="panel-head">Reply and update</div>
        <div class="panel-body">
            <div class="form-row">
                <span class="form-label">Reply to the requester</span>
                <asp:TextBox ID="txtReply" runat="server" TextMode="MultiLine" Rows="4" />
            </div>
            <div class="form-row">
                <span class="form-label">Status</span>
                <asp:DropDownList ID="ddlStatus" runat="server" />
            </div>
            <asp:Button ID="btnReply" runat="server" Text="Save" OnClick="btnReply_Click" />
        </div>
    </asp:Panel>

    <div class="dept-list">
        <a href="HelpdeskAdmin.aspx">All</a>
        <a href="HelpdeskAdmin.aspx?status=active">Needs attention</a>
        <% foreach (string statusName in TicketStore.Statuses) { %>
        <a href="HelpdeskAdmin.aspx?status=<%= Server.UrlEncode(statusName) %>"><%: statusName %></a>
        <% } %>
    </div>

    <div class="panel">
        <div class="panel-head">Tickets</div>
        <div class="panel-body flush">
            <table class="grid">
                <tr>
                    <th>#</th>
                    <th>Subject</th>
                    <th>Requester</th>
                    <th>Category</th>
                    <th>Urgency</th>
                    <th>Status</th>
                    <th>Raised</th>
                </tr>
                <% int shown = 0; %>
                <% foreach (Ticket ticket in Queue) { if (!Shown(ticket)) { continue; } shown++; %>
                <tr>
                    <td><a href="HelpdeskAdmin.aspx?id=<%= ticket.Id %>"><%= ticket.Id %></a></td>
                    <td><a href="HelpdeskAdmin.aspx?id=<%= ticket.Id %>"><%= ticket.Subject %></a></td>
                    <td><%= ticket.OwnerName %><br /><span class="small muted"><%: ticket.Department %></span></td>
                    <td><%: ticket.Category %></td>
                    <td><span class="<%= PageUtil.UrgencyCss(ticket.Urgency) %>"><%: ticket.Urgency %></span></td>
                    <td><span class="<%= PageUtil.StatusCss(ticket.Status) %>"><%: ticket.Status %></span></td>
                    <td class="nowrap"><%: PageUtil.Day(ticket.Created) %></td>
                </tr>
                <% } %>
                <% if (shown == 0) { %>
                <tr><td colspan="7" class="muted">No tickets match.</td></tr>
                <% } %>
            </table>
        </div>
    </div>

</asp:Content>
