<%@ Page Language="C#" MasterPageFile="~/Site.master" Title="Reports" ValidateRequest="false" %>
<%@ Import Namespace="System.Collections.Generic" %>
<%@ Import Namespace="System.Text" %>
<script runat="server">
    protected string ReportTitle = "";
    protected string ReportNote = "";
    protected bool HasRun = false;
    protected List<string> Columns = new List<string>();
    protected List<string[]> Rows = new List<string[]>();

    protected void Page_Load(object sender, EventArgs e)
    {
        if (IsPostBack)
        {
            return;
        }
        string name = PageUtil.Query(Request, "report");
        if (name.Length == 0)
        {
            return;
        }
        if (ddlReport.Items.FindByValue(name) != null)
        {
            ddlReport.SelectedValue = name;
        }
        Build(name);
        if (string.Equals(PageUtil.Query(Request, "format"), "csv", StringComparison.OrdinalIgnoreCase))
        {
            SendCsv();
        }
    }

    protected void btnRun_Click(object sender, EventArgs e)
    {
        Build(ddlReport.SelectedValue);
    }

    protected void btnExport_Click(object sender, EventArgs e)
    {
        Build(ddlReport.SelectedValue);
        SendCsv();
    }

    private string ManagerName(Employee emp)
    {
        Employee boss = SiteData.FindEmployee(emp.ManagerId);
        if (boss == null)
        {
            return "";
        }
        return boss.Name;
    }

    private DateTime AnniversaryIn(DateTime hired, int year)
    {
        int day = hired.Day;
        if (hired.Month == 2 && day == 29 && !DateTime.IsLeapYear(year))
        {
            day = 28;
        }
        return new DateTime(year, hired.Month, day);
    }

    private int CompareRowsByDate(string[] a, string[] b)
    {
        return string.Compare(a[a.Length - 1], b[b.Length - 1], StringComparison.Ordinal);
    }

    private void Build(string name)
    {
        Columns.Clear();
        Rows.Clear();
        HasRun = true;

        List<Employee> all = SiteData.Employees;
        DateTime today = DateTime.Today;

        if (name == "newhires")
        {
            ReportTitle = "New hires in " + today.Year;
            ReportNote = "Everyone with a start date in the current calendar year.";
            Columns.AddRange(new string[] { "Name", "Title", "Department", "Office", "Manager", "Start date" });
            for (int i = 0; i < all.Count; i++)
            {
                Employee emp = all[i];
                if (emp.HasHired && emp.Hired.Year == today.Year)
                {
                    Rows.Add(new string[] { emp.Name, emp.Title, emp.Department, emp.Office, ManagerName(emp), emp.Hired.ToString("yyyy-MM-dd") });
                }
            }
            Rows.Sort(CompareRowsByDate);
        }
        else if (name == "anniversaries")
        {
            ReportTitle = "Upcoming work anniversaries";
            ReportNote = "Work anniversaries falling in the next 60 days, for service awards.";
            Columns.AddRange(new string[] { "Name", "Department", "Email", "Start date", "Years", "Anniversary" });
            for (int i = 0; i < all.Count; i++)
            {
                Employee emp = all[i];
                if (!emp.HasHired)
                {
                    continue;
                }
                DateTime next = AnniversaryIn(emp.Hired, today.Year);
                if (next < today)
                {
                    next = AnniversaryIn(emp.Hired, today.Year + 1);
                }
                int years = next.Year - emp.Hired.Year;
                if (years >= 1 && (next - today).TotalDays <= 60)
                {
                    Rows.Add(new string[] { emp.Name, emp.Department, emp.Email, emp.Hired.ToString("yyyy-MM-dd"), years.ToString(), next.ToString("yyyy-MM-dd") });
                }
            }
            Rows.Sort(CompareRowsByDate);
        }
        else if (name == "roster")
        {
            ReportTitle = "Staff roster";
            ReportNote = "Full staff list with reporting lines.";
            Columns.AddRange(new string[] { "Staff no.", "Name", "Title", "Department", "Office", "Email", "Phone", "Manager", "Start date" });
            for (int i = 0; i < all.Count; i++)
            {
                Employee emp = all[i];
                Rows.Add(new string[] { emp.Id.ToString(), emp.Name, emp.Title, emp.Department, emp.Office, emp.Email, emp.Phone, ManagerName(emp), emp.HasHired ? emp.Hired.ToString("yyyy-MM-dd") : "" });
            }
        }
        else
        {
            ReportTitle = "Headcount by department";
            ReportNote = "Current headcount from the staff list.";
            Columns.AddRange(new string[] { "Department", "Headcount", "Share of staff", "Joined this year" });
            List<string> departments = SiteData.Departments();
            for (int d = 0; d < departments.Count; d++)
            {
                int count = 0;
                int joined = 0;
                for (int i = 0; i < all.Count; i++)
                {
                    if (string.Equals(all[i].Department, departments[d], StringComparison.OrdinalIgnoreCase))
                    {
                        count++;
                        if (all[i].HasHired && all[i].Hired.Year == today.Year)
                        {
                            joined++;
                        }
                    }
                }
                string share = "0%";
                if (all.Count > 0)
                {
                    share = (count * 100.0 / all.Count).ToString("0.0") + "%";
                }
                Rows.Add(new string[] { departments[d], count.ToString(), share, joined.ToString() });
            }
            Rows.Add(new string[] { "Total", all.Count.ToString(), "100.0%", "" });
        }
    }

    private string CsvField(string value)
    {
        if (value == null)
        {
            return "";
        }
        if (value.IndexOf(',') >= 0 || value.IndexOf('"') >= 0 || value.IndexOf('\n') >= 0)
        {
            return "\"" + value.Replace("\"", "\"\"") + "\"";
        }
        return value;
    }

    private string CsvLine(string[] fields)
    {
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < fields.Length; i++)
        {
            if (i > 0)
            {
                sb.Append(",");
            }
            sb.Append(CsvField(fields[i]));
        }
        return sb.ToString();
    }

    private void SendCsv()
    {
        StringBuilder sb = new StringBuilder();
        sb.AppendLine(CsvLine(Columns.ToArray()));
        for (int i = 0; i < Rows.Count; i++)
        {
            sb.AppendLine(CsvLine(Rows[i]));
        }

        string fileName = ReportTitle.ToLowerInvariant().Replace(" ", "-") + "-" + DateTime.Today.ToString("yyyyMMdd") + ".csv";
        AppLog.Write("reports", "Export: " + ReportTitle + " (" + Rows.Count + " rows)");

        Response.Clear();
        Response.ContentType = "text/csv";
        Response.AddHeader("Content-Disposition", "attachment; filename=" + fileName);
        Response.Write(sb.ToString());
        Response.End();
    }
</script>

<asp:Content ID="Main" ContentPlaceHolderID="MainContent" runat="server">

    <div class="page-head">
        <h1>Reports</h1>
        <p>Standard staff reports for HR and IT. Results can be exported for Excel.</p>
    </div>

    <div class="panel">
        <div class="panel-body inline-form">
            <span class="form-label">Report</span>
            <asp:DropDownList ID="ddlReport" runat="server">
                <asp:ListItem Value="headcount" Text="Headcount by department" />
                <asp:ListItem Value="newhires" Text="New hires this year" />
                <asp:ListItem Value="anniversaries" Text="Upcoming work anniversaries" />
                <asp:ListItem Value="roster" Text="Staff roster" />
            </asp:DropDownList>
            <asp:Button ID="btnRun" runat="server" Text="Run report" OnClick="btnRun_Click" />
            <asp:Button ID="btnExport" runat="server" Text="Export CSV" CssClass="btn-secondary" OnClick="btnExport_Click" />
        </div>
    </div>

    <% if (HasRun) { %>
    <div class="panel">
        <div class="panel-head"><%: ReportTitle %> <span class="muted">(<%= Rows.Count %> rows)</span></div>
        <div class="panel-body flush">
            <table class="grid">
                <tr>
                    <% foreach (string column in Columns) { %>
                    <th><%: column %></th>
                    <% } %>
                </tr>
                <% foreach (string[] row in Rows) { %>
                <tr>
                    <% foreach (string cell in row) { %>
                    <td><%: cell %></td>
                    <% } %>
                </tr>
                <% } %>
                <% if (Rows.Count == 0) { %>
                <tr><td colspan="<%= Columns.Count %>" class="muted">Nothing to report.</td></tr>
                <% } %>
            </table>
        </div>
    </div>
    <p class="small muted"><%: ReportNote %> Run on <%: PageUtil.When(DateTime.Now) %> by <%: IntranetUser.CurrentOrGuest.DisplayName %>.</p>
    <% } %>

</asp:Content>
