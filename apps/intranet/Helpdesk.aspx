<%@ Page Language="C#" MasterPageFile="~/Site.master" Title="IT Help Desk" ValidateRequest="false" %>
<%@ Import Namespace="System.Collections.Generic" %>
<script runat="server">
    protected IntranetUser Me;
    protected List<Ticket> MyTickets = new List<Ticket>();
    protected string Notice = "";
    protected string NoticeCss = "notice notice-ok";

    protected void Page_Init(object sender, EventArgs e)
    {
        for (int i = 0; i < TicketStore.Categories.Length; i++)
        {
            ddlCategory.Items.Add(new ListItem(TicketStore.Categories[i]));
        }
        for (int i = 0; i < TicketStore.Urgencies.Length; i++)
        {
            ddlUrgency.Items.Add(new ListItem(TicketStore.Urgencies[i]));
        }
    }

    protected void Page_Load(object sender, EventArgs e)
    {
        Me = IntranetUser.CurrentOrGuest;
        if (!IsPostBack)
        {
            ddlUrgency.SelectedValue = "Normal";
            string wanted = PageUtil.Query(Request, "category");
            if (wanted.Length > 0 && ddlCategory.Items.FindByValue(wanted) != null)
            {
                ddlCategory.SelectedValue = wanted;
            }
        }
    }

    protected void btnSubmit_Click(object sender, EventArgs e)
    {
        string subject = txtSubject.Text.Trim();
        string description = txtDescription.Text.Trim();
        if (subject.Length == 0 || description.Length == 0)
        {
            Notice = "Please give the ticket a subject and describe the problem.";
            NoticeCss = "notice notice-warn";
            return;
        }

        Ticket t = new Ticket();
        t.Owner = Me.UserName;
        t.OwnerName = Me.DisplayName;
        t.OwnerEmail = Me.Email;
        t.Department = Me.Department;
        t.Subject = subject;
        t.Category = ddlCategory.SelectedValue;
        t.Urgency = ddlUrgency.SelectedValue;
        t.Description = description;
        t.Status = "Open";
        t.Created = DateTime.Now;

        int id = TicketStore.Add(t);
        AppLog.Write("helpdesk", "Ticket " + id + " raised (" + t.Category + ", " + t.Urgency + "): " + subject);

        txtSubject.Text = "";
        txtDescription.Text = "";
        Notice = "Ticket #" + id + " has been raised. The help desk will reply here and by email.";
        NoticeCss = "notice notice-ok";
    }

    protected void Page_PreRender(object sender, EventArgs e)
    {
        MyTickets = TicketStore.ForOwner(Me.UserName);
    }
</script>

<asp:Content ID="Main" ContentPlaceHolderID="MainContent" runat="server">

    <div class="page-head">
        <h1>IT Help Desk</h1>
        <p>Raise a ticket for anything IT related. For urgent problems call the help desk or email <a href="mailto:<%: SiteData.HelpdeskEmail %>"><%: SiteData.HelpdeskEmail %></a>.</p>
    </div>

    <% if (Notice.Length > 0) { %>
    <div class="<%= NoticeCss %>"><%: Notice %></div>
    <% } %>

    <div class="col-main">

        <div class="panel">
            <div class="panel-head">My tickets <span class="muted">(<%= MyTickets.Count %>)</span></div>
            <div class="panel-body flush">
                <table class="grid">
                    <tr>
                        <th>#</th>
                        <th>Subject</th>
                        <th>Category</th>
                        <th>Urgency</th>
                        <th>Status</th>
                        <th>Raised</th>
                    </tr>
                    <% foreach (Ticket ticket in MyTickets) { %>
                    <tr>
                        <td><a href="Ticket.aspx?id=<%= ticket.Id %>"><%= ticket.Id %></a></td>
                        <td><a href="Ticket.aspx?id=<%= ticket.Id %>"><%: ticket.Subject %></a></td>
                        <td><%: ticket.Category %></td>
                        <td><span class="<%= PageUtil.UrgencyCss(ticket.Urgency) %>"><%: ticket.Urgency %></span></td>
                        <td><span class="<%= PageUtil.StatusCss(ticket.Status) %>"><%: ticket.Status %></span></td>
                        <td class="nowrap"><%: PageUtil.Day(ticket.Created) %></td>
                    </tr>
                    <% } %>
                    <% if (MyTickets.Count == 0) { %>
                    <tr><td colspan="6" class="muted">You have not raised any tickets yet.</td></tr>
                    <% } %>
                </table>
            </div>
        </div>

        <div class="panel">
            <div class="panel-head">Before you raise a ticket</div>
            <div class="panel-body">
                <ul>
                    <li>Restart the application, then the computer. It fixes more than it should.</li>
                    <li>Locked out or password expired? The help desk can only reset it by phone, after checking who you are.</li>
                    <li>For <%: SiteData.LobApp %> problems, include the record or screen you were on and the exact error message.</li>
                    <li>Never put a password in a ticket.</li>
                </ul>
            </div>
        </div>

    </div>

    <div class="col-side">

        <div class="panel">
            <div class="panel-head">New ticket</div>
            <div class="panel-body">
                <div class="form-row">
                    <span class="form-label">Subject</span>
                    <asp:TextBox ID="txtSubject" runat="server" CssClass="input-wide" MaxLength="200" />
                </div>
                <div class="form-row">
                    <span class="form-label">Category</span>
                    <asp:DropDownList ID="ddlCategory" runat="server" />
                </div>
                <div class="form-row">
                    <span class="form-label">Urgency</span>
                    <asp:DropDownList ID="ddlUrgency" runat="server" />
                </div>
                <div class="form-row">
                    <span class="form-label">What is the problem?</span>
                    <asp:TextBox ID="txtDescription" runat="server" TextMode="MultiLine" Rows="7" />
                </div>
                <asp:Button ID="btnSubmit" runat="server" Text="Raise ticket" OnClick="btnSubmit_Click" />
            </div>
        </div>

    </div>

</asp:Content>
