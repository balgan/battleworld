<%@ Page Language="C#" MasterPageFile="~/Site.master" Title="Announcements" ValidateRequest="false" %>
<%@ Import Namespace="System.Collections.Generic" %>
<script runat="server">
    protected List<Announcement> Posts = new List<Announcement>();
    protected string Notice = "";
    protected string NoticeCss = "notice notice-ok";

    protected void Page_Init(object sender, EventArgs e)
    {
        for (int i = 0; i < AnnouncementStore.Categories.Length; i++)
        {
            ddlCategory.Items.Add(new ListItem(AnnouncementStore.Categories[i]));
        }
    }

    protected void Page_Load(object sender, EventArgs e)
    {
        if (IsPostBack)
        {
            return;
        }

        IntranetUser me = IntranetUser.CurrentOrGuest;
        txtAuthor.Text = me.Department.Length > 0 ? me.Department : me.DisplayName;

        int removeId = StoreUtil.ParseInt(Request.QueryString["delete"], 0);
        if (removeId > 0)
        {
            bool removed = AnnouncementStore.Delete(removeId);
            AppLog.Write("announcements", "Announcement " + removeId + (removed ? " removed" : " not found"));
            Response.Redirect("Announcements.aspx?removed=1");
            return;
        }
        if (PageUtil.Query(Request, "removed") == "1")
        {
            Notice = "The announcement has been removed.";
        }
    }

    protected void btnPost_Click(object sender, EventArgs e)
    {
        string title = txtTitle.Text.Trim();
        string body = txtBody.Text.Trim();
        if (title.Length == 0 || body.Length == 0)
        {
            Notice = "An announcement needs a headline and some text.";
            NoticeCss = "notice notice-warn";
            return;
        }

        IntranetUser me = IntranetUser.CurrentOrGuest;
        string author = txtAuthor.Text.Trim();
        if (author.Length == 0)
        {
            author = me.DisplayName;
        }

        int id = AnnouncementStore.Add(title, body, author, ddlCategory.SelectedValue, chkPinned.Checked);
        AppLog.Write("announcements", "Announcement " + id + " posted: " + title);

        txtTitle.Text = "";
        txtBody.Text = "";
        chkPinned.Checked = false;
        Notice = "Your announcement is now on the home page.";
        NoticeCss = "notice notice-ok";
    }

    protected void Page_PreRender(object sender, EventArgs e)
    {
        Posts = AnnouncementStore.All();
    }
</script>

<asp:Content ID="Main" ContentPlaceHolderID="MainContent" runat="server">

    <div class="page-head">
        <h1>Announcements</h1>
        <p>Post news to the intranet home page. For HR and IT use.</p>
    </div>

    <% if (Notice.Length > 0) { %>
    <div class="<%= NoticeCss %>"><%: Notice %></div>
    <% } %>

    <div class="col-main">

        <div class="panel">
            <div class="panel-head">New announcement</div>
            <div class="panel-body">
                <div class="form-row">
                    <span class="form-label">Headline</span>
                    <asp:TextBox ID="txtTitle" runat="server" CssClass="input-wide" MaxLength="200" />
                </div>
                <div class="form-row">
                    <span class="form-label">Text</span>
                    <asp:TextBox ID="txtBody" runat="server" TextMode="MultiLine" Rows="10" />
                    <span class="hint">HTML is allowed for formatting: &lt;p&gt;, &lt;strong&gt;, &lt;em&gt;, &lt;ul&gt;, &lt;li&gt;, &lt;a href&gt;, &lt;img&gt;.</span>
                </div>
                <div class="form-row">
                    <span class="form-label">Category</span>
                    <asp:DropDownList ID="ddlCategory" runat="server" />
                </div>
                <div class="form-row">
                    <span class="form-label">Posted by</span>
                    <asp:TextBox ID="txtAuthor" runat="server" CssClass="input-medium" MaxLength="80" />
                </div>
                <div class="form-row">
                    <asp:CheckBox ID="chkPinned" runat="server" Text=" Pin to the top of the home page" />
                </div>
                <asp:Button ID="btnPost" runat="server" Text="Post announcement" OnClick="btnPost_Click" />
            </div>
        </div>

    </div>

    <div class="col-side">

        <div class="panel">
            <div class="panel-head">Current announcements <span class="muted">(<%= Posts.Count %>)</span></div>
            <div class="panel-body flush">
                <ul class="link-list">
                    <% foreach (Announcement post in Posts) { %>
                    <li>
                        <strong><%: post.Title %></strong>
                        <span class="sub">
                            <%: post.Author %> &middot; <%: PageUtil.Day(post.Posted) %><% if (post.Pinned) { %> &middot; pinned<% } %>
                            &middot; <a href="Announcements.aspx?delete=<%= post.Id %>" onclick="return confirm('Remove this announcement from the home page?');">Remove</a>
                        </span>
                    </li>
                    <% } %>
                    <% if (Posts.Count == 0) { %>
                    <li class="muted">Nothing has been posted.</li>
                    <% } %>
                </ul>
            </div>
        </div>

        <div class="panel">
            <div class="panel-head">House rules</div>
            <div class="panel-body small">
                <p>Keep it short, say who to contact, and remove posts once they are out of date.</p>
                <p>Everything posted here is visible to all staff on the <a href="<%= ResolveUrl("~/Default.aspx") %>">home page</a>.</p>
            </div>
        </div>

    </div>

</asp:Content>
