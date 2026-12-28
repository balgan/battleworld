<%@ Page Language="C#" MasterPageFile="~/Site.master" Title="Staff Profile" ValidateRequest="false" %>
<%@ Import Namespace="System.Collections.Generic" %>
<script runat="server">
    protected Employee Emp;
    protected Employee Boss;
    protected DirectoryPerson Account;
    protected string AccountName = "";
    protected List<Employee> Team = new List<Employee>();
    protected List<Ticket> Tickets = new List<Ticket>();

    protected void Page_Load(object sender, EventArgs e)
    {
        IntranetUser me = IntranetUser.CurrentOrGuest;
        int id = StoreUtil.ParseInt(Request.QueryString["id"], 0);
        if (id == 0)
        {
            id = me.EmployeeId;
        }

        Emp = SiteData.FindEmployee(id);
        if (Emp == null)
        {
            return;
        }

        Page.Title = Emp.Name;
        Boss = SiteData.FindEmployee(Emp.ManagerId);
        Team = SiteData.DirectReports(Emp.Id);
        Team.Sort(SiteData.CompareByName);

        Account = AdDirectory.FindForEmployee(Emp);
        AccountName = Emp.Sam;
        if (Account != null && Account.Sam.Length > 0)
        {
            AccountName = Account.Sam;
        }
        Tickets = TicketStore.ForOwner(AccountName);

        AppLog.Write("directory", "Profile viewed: " + Emp.Name + " (id " + Emp.Id + ")");
    }
</script>

<asp:Content ID="Main" ContentPlaceHolderID="MainContent" runat="server">

    <div class="breadcrumb"><a href="Directory.aspx">Staff Directory</a> &raquo; Profile</div>

    <% if (Emp == null) { %>

    <div class="notice notice-warn">
        There is no staff record with that number. Go back to the <a href="Directory.aspx">staff directory</a> and pick a colleague from the list.
    </div>

    <% } else { %>

    <div class="person-head">
        <span class="avatar avatar-large"><%: PageUtil.Initials(Emp.Name) %></span>
        <h1><%: Emp.Name %></h1>
        <div class="title"><%: Emp.Title %></div>
        <div class="muted"><%: Emp.Department %> &middot; <%: Emp.Office %></div>
        <div class="clear"></div>
    </div>

    <div class="col-main">

        <div class="panel">
            <div class="panel-head">Contact</div>
            <div class="panel-body">
                <table class="detail">
                    <tr><th>Email</th><td><a href="mailto:<%: Emp.Email %>"><%: Emp.Email %></a></td></tr>
                    <tr><th>Phone</th><td><%: Emp.Phone %></td></tr>
                    <tr><th>Office</th><td><%: Emp.Office %></td></tr>
                    <tr><th>Department</th><td><a href="Directory.aspx?dept=<%= Server.UrlEncode(Emp.Department) %>"><%: Emp.Department %></a></td></tr>
                    <tr>
                        <th>Reports to</th>
                        <td>
                            <% if (Boss != null) { %>
                            <a href="Person.aspx?id=<%= Boss.Id %>"><%: Boss.Name %></a> <span class="muted">(<%: Boss.Title %>)</span>
                            <% } else { %>
                            <span class="muted">Nobody (top of the organization)</span>
                            <% } %>
                        </td>
                    </tr>
                    <% if (Emp.HasHired) { %>
                    <tr><th>Start date</th><td><%: Emp.Hired.ToString("MMMM d, yyyy") %> <span class="muted">(<%= Emp.YearsOfService(DateTime.Today) %> years of service)</span></td></tr>
                    <% } %>
                    <tr><th>Staff number</th><td><%= Emp.Id %></td></tr>
                </table>
            </div>
        </div>

        <% if (Emp.Bio.Length > 0) { %>
        <div class="panel">
            <div class="panel-head">About</div>
            <div class="panel-body"><p><%: Emp.Bio %></p></div>
        </div>
        <% } %>

        <div class="panel">
            <div class="panel-head">Help desk tickets</div>
            <div class="panel-body flush">
                <table class="grid">
                    <tr><th>#</th><th>Subject</th><th>Category</th><th>Status</th><th>Raised</th></tr>
                    <% foreach (Ticket ticket in Tickets) { %>
                    <tr>
                        <td><a href="Ticket.aspx?id=<%= ticket.Id %>"><%= ticket.Id %></a></td>
                        <td><a href="Ticket.aspx?id=<%= ticket.Id %>"><%: ticket.Subject %></a></td>
                        <td><%: ticket.Category %></td>
                        <td><span class="<%= PageUtil.StatusCss(ticket.Status) %>"><%: ticket.Status %></span></td>
                        <td class="nowrap"><%: PageUtil.Day(ticket.Created) %></td>
                    </tr>
                    <% } %>
                    <% if (Tickets.Count == 0) { %>
                    <tr><td colspan="5" class="muted">No tickets on record.</td></tr>
                    <% } %>
                </table>
            </div>
        </div>

    </div>

    <div class="col-side">

        <div class="panel">
            <div class="panel-head">Network account</div>
            <div class="panel-body">
                <table class="detail">
                    <tr><th style="width: 110px;">User name</th><td><%: SiteData.Setting("DomainNetbios", "") + "\\" + AccountName %></td></tr>
                    <% if (Account != null) { %>
                    <tr><th>Status</th><td><%: Account.AccountFlags %></td></tr>
                    <tr><th>Password set</th><td><%: Account.PasswordLastSet %></td></tr>
                    <tr><th>Last sign-in</th><td><%: Account.LastLogon %></td></tr>
                    <tr><th>Created</th><td><%: Account.Created %></td></tr>
                    <% if (Account.Description.Length > 0) { %>
                    <tr><th>Notes</th><td><%: Account.Description %></td></tr>
                    <% } %>
                    <tr>
                        <th>Member of</th>
                        <td>
                            <% foreach (string groupName in Account.Groups) { %>
                            <span class="tag"><%: groupName %></span>
                            <% } %>
                            <% if (Account.Groups.Count == 0) { %><span class="muted">No groups listed</span><% } %>
                        </td>
                    </tr>
                    <% } else { %>
                    <tr><th>Status</th><td class="muted">Directory details are not available at the moment.</td></tr>
                    <% } %>
                </table>
            </div>
        </div>

        <div class="panel">
            <div class="panel-head">Direct reports <span class="muted">(<%= Team.Count %>)</span></div>
            <div class="panel-body flush">
                <ul class="link-list">
                    <% foreach (Employee report in Team) { %>
                    <li>
                        <a href="Person.aspx?id=<%= report.Id %>"><%: report.Name %></a>
                        <span class="sub"><%: report.Title %></span>
                    </li>
                    <% } %>
                    <% if (Team.Count == 0) { %>
                    <li class="muted">No direct reports.</li>
                    <% } %>
                </ul>
            </div>
        </div>

    </div>

    <% } %>

</asp:Content>
