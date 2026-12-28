<%@ Page Language="C#" MasterPageFile="~/Site.master" Title="Staff Directory" ValidateRequest="false" %>
<%@ Import Namespace="System.Collections.Generic" %>
<script runat="server">
    protected string Term = "";
    protected string Dept = "";
    protected string Heading = "All staff";
    protected string LdapError = "";
    protected bool Searched = false;
    protected List<DirectoryPerson> People = new List<DirectoryPerson>();
    protected List<string> DeptNames = new List<string>();

    protected void Page_Load(object sender, EventArgs e)
    {
        DeptNames = SiteData.Departments();
        Term = PageUtil.Query(Request, "q");
        Dept = PageUtil.Query(Request, "dept");

        if (IsPostBack)
        {
            return;
        }
        txtSearch.Text = Term;

        if (Term.Length > 0)
        {
            Searched = true;
            Heading = "Results for \"" + Term + "\"";
            try
            {
                People = AdDirectory.Search(Term);
            }
            catch (Exception ex)
            {
                LdapError = ex.Message;
                People = FromEmployees(SiteData.SearchEmployees(Term));
                AppLog.Write("directory", "Directory search failed for '" + Term + "': " + ex.Message);
            }
            AppLog.Write("directory", "Search '" + Term + "': " + People.Count + " entries");
        }
        else if (Dept.Length > 0)
        {
            Heading = Dept;
            People = FromEmployees(SiteData.InDepartment(Dept));
        }
        else
        {
            People = FromEmployees(SiteData.Employees);
        }
        People.Sort(CompareByName);
    }

    protected void btnSearch_Click(object sender, EventArgs e)
    {
        Response.Redirect("Directory.aspx?q=" + Server.UrlEncode(txtSearch.Text.Trim()));
    }

    private int CompareByName(DirectoryPerson a, DirectoryPerson b)
    {
        return string.Compare(a.Name, b.Name, StringComparison.OrdinalIgnoreCase);
    }

    private List<DirectoryPerson> FromEmployees(List<Employee> source)
    {
        List<DirectoryPerson> list = new List<DirectoryPerson>();
        for (int i = 0; i < source.Count; i++)
        {
            Employee emp = source[i];
            DirectoryPerson p = new DirectoryPerson();
            p.Sam = emp.Sam;
            p.Name = emp.Name;
            p.Title = emp.Title;
            p.Department = emp.Department;
            p.Email = emp.Email;
            p.Phone = emp.Phone;
            p.Office = emp.Office;
            list.Add(p);
        }
        return list;
    }

    protected int EmployeeIdFor(DirectoryPerson p)
    {
        Employee emp = SiteData.FindByEmail(p.Email);
        if (emp == null)
        {
            emp = SiteData.FindByName(p.Name);
        }
        if (emp == null)
        {
            return 0;
        }
        return emp.Id;
    }
</script>

<asp:Content ID="Main" ContentPlaceHolderID="MainContent" runat="server">

    <div class="page-head">
        <h1>Staff Directory</h1>
        <p>Search by name or email address, or pick a department. Contact details come from the company directory.</p>
    </div>

    <div class="panel">
        <div class="panel-body inline-form">
            <asp:TextBox ID="txtSearch" runat="server" CssClass="input-medium" MaxLength="256" />
            <asp:Button ID="btnSearch" runat="server" Text="Search" OnClick="btnSearch_Click" />
            <a class="btn btn-secondary" href="Directory.aspx">Show everyone</a>
        </div>
    </div>

    <div class="dept-list">
        <% foreach (string deptName in DeptNames) { %>
        <a href="Directory.aspx?dept=<%= Server.UrlEncode(deptName) %>"><%: deptName %></a>
        <% } %>
    </div>

    <% if (LdapError.Length > 0) { %>
    <div class="notice notice-warn">
        The directory service did not complete the search (<%: LdapError %>). Showing the cached staff list instead; some details may be out of date.
    </div>
    <% } %>

    <div class="panel">
        <div class="panel-head"><%: Heading %> <span class="muted">(<%= People.Count %>)</span></div>
        <div class="panel-body flush">
            <table class="grid">
                <tr>
                    <th>Name</th>
                    <th>Title</th>
                    <th>Department</th>
                    <th>Email</th>
                    <th>Phone</th>
                    <th>Notes</th>
                </tr>
                <% foreach (DirectoryPerson person in People) { int personId = EmployeeIdFor(person); %>
                <tr>
                    <td class="nowrap">
                        <span class="avatar"><%: PageUtil.Initials(person.Name) %></span>
                        <% if (personId > 0) { %><a href="Person.aspx?id=<%= personId %>"><%: person.Name %></a><% } else { %><%: person.Name %><% } %>
                        <% if (person.Sam.Length > 0) { %><span class="small muted">&nbsp;<%: person.Sam %></span><% } %>
                    </td>
                    <td><%: person.Title %></td>
                    <td><%: person.Department %><% if (person.Office.Length > 0) { %><br /><span class="small muted"><%: person.Office %></span><% } %></td>
                    <td><% if (person.Email.Length > 0) { %><a href="mailto:<%: person.Email %>"><%: person.Email %></a><% } %></td>
                    <td class="nowrap"><%: person.Phone %></td>
                    <td class="small"><%: person.Description %></td>
                </tr>
                <% } %>
                <% if (People.Count == 0) { %>
                <tr>
                    <td colspan="6" class="muted">Nobody matched<% if (Searched) { %> "<%: Term %>"<% } %>. Try part of a first or last name.</td>
                </tr>
                <% } %>
            </table>
        </div>
    </div>

</asp:Content>
