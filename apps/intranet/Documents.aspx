<%@ Page Language="C#" MasterPageFile="~/Site.master" Title="Shared Documents" ValidateRequest="false" %>
<%@ Import Namespace="System.IO" %>
<%@ Import Namespace="System.Collections.Generic" %>
<script runat="server">
    protected List<DocumentInfo> Library = new List<DocumentInfo>();
    protected string CategoryFilter = "";
    protected string FolderUrl = "";
    protected string Notice = "";
    protected string NoticeCss = "notice notice-ok";

    protected void Page_Init(object sender, EventArgs e)
    {
        for (int i = 0; i < DocumentIndex.Categories.Length; i++)
        {
            ddlCategory.Items.Add(new ListItem(DocumentIndex.Categories[i]));
        }
    }

    protected void Page_Load(object sender, EventArgs e)
    {
        FolderUrl = ResolveUrl(DocumentIndex.UploadFolder);
        CategoryFilter = PageUtil.Query(Request, "category");
    }

    protected void btnUpload_Click(object sender, EventArgs e)
    {
        if (!fuDocument.HasFile)
        {
            Notice = "Choose a file to upload first.";
            NoticeCss = "notice notice-warn";
            return;
        }

        IntranetUser me = IntranetUser.CurrentOrGuest;
        string folder = Server.MapPath(DocumentIndex.UploadFolder);
        if (!Directory.Exists(folder))
        {
            Directory.CreateDirectory(folder);
        }

        string fileName = fuDocument.FileName;
        string target = Path.Combine(folder, fileName);
        fuDocument.SaveAs(target);

        DocumentIndex.Record(fileName, ddlCategory.SelectedValue, me.DisplayName);
        AppLog.Write("documents", "Upload: " + fileName + " (" + fuDocument.PostedFile.ContentLength + " bytes, category " + ddlCategory.SelectedValue + ")");

        Notice = fileName + " has been added to the library.";
        NoticeCss = "notice notice-ok";
    }

    protected void Page_PreRender(object sender, EventArgs e)
    {
        Library = DocumentIndex.Files();
    }

    protected bool Shown(DocumentInfo doc)
    {
        if (CategoryFilter.Length == 0)
        {
            return true;
        }
        return string.Equals(doc.Category, CategoryFilter, StringComparison.OrdinalIgnoreCase);
    }
</script>

<asp:Content ID="Main" ContentPlaceHolderID="MainContent" runat="server">

    <div class="page-head">
        <h1>Shared Documents</h1>
        <p>Policies, schedules, forms and anything else worth sharing with the whole company. Everyone can add documents.</p>
    </div>

    <% if (Notice.Length > 0) { %>
    <div class="<%= NoticeCss %>"><%: Notice %></div>
    <% } %>

    <div class="col-main">

        <div class="dept-list">
            <a href="Documents.aspx">All</a>
            <% foreach (string categoryName in DocumentIndex.Categories) { %>
            <a href="Documents.aspx?category=<%= Server.UrlEncode(categoryName) %>"><%: categoryName %></a>
            <% } %>
        </div>

        <div class="panel">
            <div class="panel-head">
                <% if (CategoryFilter.Length > 0) { %><%: CategoryFilter %><% } else { %>All documents<% } %>
                <a class="more" href="<%= FolderUrl %>" target="_blank">Browse the folder</a>
            </div>
            <div class="panel-body flush">
                <table class="grid">
                    <tr>
                        <th>Document</th>
                        <th>Category</th>
                        <th>Size</th>
                        <th>Modified</th>
                        <th>Added by</th>
                        <th></th>
                    </tr>
                    <% int shown = 0; %>
                    <% foreach (DocumentInfo doc in Library) { if (!Shown(doc)) { continue; } shown++; %>
                    <tr>
                        <td><span class="tag"><%: doc.Extension %></span> <a href="<%= FolderUrl %><%= Server.UrlPathEncode(doc.FileName) %>" target="_blank"><%: doc.FileName %></a></td>
                        <td><%: doc.Category %></td>
                        <td class="nowrap"><%: doc.SizeText %></td>
                        <td class="nowrap"><%: PageUtil.When(doc.Modified) %></td>
                        <td><%: doc.UploadedBy %></td>
                        <td class="right nowrap"><a href="Download.ashx?file=<%= Server.UrlEncode(doc.FileName) %>">Download</a></td>
                    </tr>
                    <% } %>
                    <% if (shown == 0) { %>
                    <tr><td colspan="6" class="muted">No documents in this category yet.</td></tr>
                    <% } %>
                </table>
            </div>
        </div>

    </div>

    <div class="col-side">

        <div class="panel">
            <div class="panel-head">Add a document</div>
            <div class="panel-body">
                <div class="form-row">
                    <span class="form-label">File</span>
                    <asp:FileUpload ID="fuDocument" runat="server" />
                </div>
                <div class="form-row">
                    <span class="form-label">Category</span>
                    <asp:DropDownList ID="ddlCategory" runat="server" />
                </div>
                <asp:Button ID="btnUpload" runat="server" Text="Upload" OnClick="btnUpload_Click" />
                <p class="small muted" style="margin-top: 10px;">
                    Up to 50 MB. Uploading a file with the same name as an existing document replaces it.
                    Please do not post anything confidential here; use your department share instead.
                </p>
            </div>
        </div>

        <div class="panel">
            <div class="panel-head">Department shares</div>
            <div class="panel-body">
                <p class="small">Working documents belong on your department share on the file server:</p>
                <p><code><%: SiteData.FileServer %></code></p>
                <p class="small muted">Lost access to a share? Raise an <a href="Helpdesk.aspx?category=Access+request">access request</a>.</p>
            </div>
        </div>

    </div>

</asp:Content>
