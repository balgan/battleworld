<%@ Page Language="C#" MasterPageFile="~/Site.master" Title="Home" ValidateRequest="false" %>
<%@ Import Namespace="System.Collections.Generic" %>
<%@ Import Namespace="System.Globalization" %>
<script runat="server">
    protected IntranetUser Me;
    protected string Greeting = "Welcome";
    protected List<Announcement> Posts = new List<Announcement>();
    protected List<Employee> Anniversaries = new List<Employee>();
    protected List<Employee> NewStarters = new List<Employee>();
    protected List<object> News = new List<object>();
    protected DateTime NewsBase = DateTime.Today;
    protected string MyShare = "";
    protected string FileHost = "";

    protected void Page_Load(object sender, EventArgs e)
    {
        Me = IntranetUser.CurrentOrGuest;

        int hour = DateTime.Now.Hour;
        if (hour < 12)
        {
            Greeting = "Good morning";
        }
        else if (hour < 18)
        {
            Greeting = "Good afternoon";
        }
        else
        {
            Greeting = "Good evening";
        }

        Posts = AnnouncementStore.All();

        DateTime today = DateTime.Today;
        List<Employee> all = SiteData.Employees;
        for (int i = 0; i < all.Count; i++)
        {
            Employee emp = all[i];
            if (!emp.HasHired)
            {
                continue;
            }
            DateTime next = NextAnniversary(emp.Hired, today);
            int daysUntil = (int)(next - today).TotalDays;
            if (daysUntil <= 7 && next.Year > emp.Hired.Year)
            {
                Anniversaries.Add(emp);
            }
            double daysHere = (today - emp.Hired).TotalDays;
            if (daysHere >= 0 && daysHere <= 120)
            {
                NewStarters.Add(emp);
            }
        }
        Anniversaries.Sort(CompareAnniversary);
        NewStarters.Sort(CompareHiredNewestFirst);
        if (NewStarters.Count > 6)
        {
            NewStarters.RemoveRange(6, NewStarters.Count - 6);
        }

        News = JsonUtil.Items(SiteData.Root, "profile.news");
        DateTime generated;
        if (DateTime.TryParseExact(JsonUtil.Str(SiteData.Root, "meta.generated", ""), "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out generated))
        {
            NewsBase = generated;
        }

        MyShare = SiteData.ShareFor(Me.Department);
        FileHost = SiteData.FileServer.TrimStart('\\');
    }

    protected DateTime AnniversaryIn(DateTime hired, int year)
    {
        int day = hired.Day;
        if (hired.Month == 2 && day == 29 && !DateTime.IsLeapYear(year))
        {
            day = 28;
        }
        return new DateTime(year, hired.Month, day);
    }

    protected DateTime NextAnniversary(DateTime hired, DateTime today)
    {
        DateTime next = AnniversaryIn(hired, today.Year);
        if (next < today)
        {
            next = AnniversaryIn(hired, today.Year + 1);
        }
        return next;
    }

    protected int CompareAnniversary(Employee a, Employee b)
    {
        DateTime today = DateTime.Today;
        return NextAnniversary(a.Hired, today).CompareTo(NextAnniversary(b.Hired, today));
    }

    protected int CompareHiredNewestFirst(Employee a, Employee b)
    {
        return b.Hired.CompareTo(a.Hired);
    }

    protected string AnniversaryText(Employee emp)
    {
        DateTime today = DateTime.Today;
        DateTime next = NextAnniversary(emp.Hired, today);
        int years = next.Year - emp.Hired.Year;
        string span = years == 1 ? "1 year" : years.ToString() + " years";
        if (next == today)
        {
            return span + " today";
        }
        return span + " on " + next.ToString("dddd, MMM d");
    }

    protected string PostedText(DateTime posted)
    {
        if (posted == DateTime.MinValue)
        {
            return "";
        }
        int days = (int)(DateTime.Today - posted.Date).TotalDays;
        if (days <= 0)
        {
            return "today";
        }
        if (days == 1)
        {
            return "yesterday";
        }
        if (days < 7)
        {
            return days.ToString() + " days ago";
        }
        return posted.ToString("MMMM d, yyyy");
    }
</script>

<asp:Content ID="Main" ContentPlaceHolderID="MainContent" runat="server">

    <div class="banner">
        <h1><%: Greeting %>, <%: Me.FirstName %></h1>
        <p><%: DateTime.Now.ToString("dddd, MMMM d, yyyy") %><% if (SiteData.Tagline.Length > 0) { %> &middot; <%: SiteData.Tagline %><% } %></p>
    </div>

    <div class="col-main">

        <div class="panel">
            <div class="panel-head">
                Company announcements
                <% if (Me.IsIT || Me.IsHR) { %><a class="more" href="Admin/Announcements.aspx">Post an announcement</a><% } %>
            </div>
            <div class="panel-body flush">
                <% if (Posts.Count == 0) { %>
                <div class="announcement muted">There are no announcements at the moment.</div>
                <% } %>
                <% foreach (Announcement post in Posts) { %>
                <div class="announcement">
                    <h3><%: post.Title %></h3>
                    <div class="meta">
                        <% if (post.Pinned) { %><span class="tag tag-pinned">Pinned</span><% } %>
                        <span class="tag"><%: post.Category %></span>
                        Posted by <%: post.Author %> <%: PostedText(post.Posted) %>
                    </div>
                    <div class="announcement-body"><%= post.Body %></div>
                </div>
                <% } %>
            </div>
        </div>

        <% if (News.Count > 0) { %>
        <div class="panel">
            <div class="panel-head">In the news</div>
            <div class="panel-body flush">
                <ul class="link-list">
                    <% for (int n = 0; n < News.Count && n < 4; n++) { %>
                    <li>
                        <strong><%: JsonUtil.Str(News[n], "title", "") %></strong>
                        <span class="sub"><%: NewsBase.AddDays(-JsonUtil.Int(News[n], "days_ago", 0)).ToString("MMMM d, yyyy") %> &middot; <%: JsonUtil.Str(News[n], "summary", "") %></span>
                    </li>
                    <% } %>
                </ul>
            </div>
        </div>
        <% } %>

    </div>

    <div class="col-side">

        <div class="panel">
            <div class="panel-head">Quick links</div>
            <div class="panel-body flush">
                <ul class="link-list">
                    <% if (SiteData.Url("mail").Length > 0) { %>
                    <li><a href="<%: SiteData.Url("mail") %>" target="_blank">Webmail</a><span class="sub">Email and calendar from any browser</span></li>
                    <% } %>
                    <% if (SiteData.Url("portal").Length > 0) { %>
                    <li><a href="<%: SiteData.Url("portal") %>" target="_blank"><%: JsonUtil.Str(SiteData.Root, "profile.portal.name", "Customer portal") %></a><span class="sub">Staff sign-in to the <%: JsonUtil.Str(SiteData.Root, "profile.portal.customer.singular", "customer") %> portal</span></li>
                    <% } %>
                    <% if (MyShare.Length > 0) { %>
                    <li><a href="file://<%: FileHost %>/<%: MyShare %>"><%: Me.Department %> file share</a><span class="sub"><%: SiteData.FileServer + "\\" + MyShare %></span></li>
                    <% } %>
                    <li><a href="file://<%: FileHost %>/">All file shares</a><span class="sub"><%: SiteData.FileServer %> &middot; open in File Explorer</span></li>
                    <li><a href="Documents.aspx">Shared documents</a><span class="sub">Policies, forms and schedules</span></li>
                    <li><a href="Helpdesk.aspx">IT help desk</a><span class="sub">Raise a ticket or check on one</span></li>
                    <li><a href="Helpdesk.aspx?category=Access+request"><%: SiteData.LobApp %> access</a><span class="sub">Request a new account or a role change</span></li>
                    <% if (Me.IsIT && SiteData.Url("git").Length > 0) { %>
                    <li><a href="<%: SiteData.Url("git") %>" target="_blank">Source control</a><span class="sub">IT only</span></li>
                    <% } %>
                    <% if (SiteData.Url("www").Length > 0) { %>
                    <li><a href="<%: SiteData.Url("www") %>" target="_blank">Company website</a><span class="sub"><%: SiteData.Url("www") %></span></li>
                    <% } %>
                </ul>
            </div>
        </div>

        <div class="panel">
            <div class="panel-head">Work anniversaries</div>
            <div class="panel-body flush">
                <ul class="link-list">
                    <% if (Anniversaries.Count == 0) { %>
                    <li class="muted">No work anniversaries in the next seven days.</li>
                    <% } %>
                    <% foreach (Employee celebrant in Anniversaries) { %>
                    <li>
                        <a href="Person.aspx?id=<%= celebrant.Id %>"><%: celebrant.Name %></a>
                        <span class="sub"><%: AnniversaryText(celebrant) %> &middot; <%: celebrant.Department %></span>
                    </li>
                    <% } %>
                </ul>
            </div>
        </div>

        <div class="panel">
            <div class="panel-head">Recently joined</div>
            <div class="panel-body flush">
                <ul class="link-list">
                    <% if (NewStarters.Count == 0) { %>
                    <li class="muted">Nobody has joined in the last few months.</li>
                    <% } %>
                    <% foreach (Employee starter in NewStarters) { %>
                    <li>
                        <a href="Person.aspx?id=<%= starter.Id %>"><%: starter.Name %></a>
                        <span class="sub"><%: starter.Title %>, <%: starter.Department %> &middot; joined <%: starter.Hired.ToString("MMM d") %></span>
                    </li>
                    <% } %>
                </ul>
            </div>
        </div>

        <div class="panel">
            <div class="panel-head">Need help?</div>
            <div class="panel-body">
                <p>IT help desk: <a href="mailto:<%: SiteData.HelpdeskEmail %>"><%: SiteData.HelpdeskEmail %></a></p>
                <p class="small muted">For anything urgent, such as a lost laptop or a suspicious email you have already clicked, call the help desk rather than raising a ticket.</p>
            </div>
        </div>

    </div>

</asp:Content>
