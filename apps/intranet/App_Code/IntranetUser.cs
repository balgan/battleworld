using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Web;
using System.Web.Security;
using System.Xml;

/// <summary>
/// The signed-in member of staff. Profile fields travel in the forms authentication ticket.
/// </summary>
public class IntranetUser
{
    public string UserName { get; set; }
    public string DisplayName { get; set; }
    public string Email { get; set; }
    public string Department { get; set; }
    public string Title { get; set; }
    public string Roles { get; set; }
    public string Source { get; set; }
    public int EmployeeId { get; set; }

    public IntranetUser()
    {
        UserName = "";
        DisplayName = "";
        Email = "";
        Department = "";
        Title = "";
        Roles = "";
        Source = "";
    }

    public bool HasRole(string role)
    {
        if (string.IsNullOrEmpty(Roles))
        {
            return false;
        }
        string[] parts = Roles.Split(',');
        for (int i = 0; i < parts.Length; i++)
        {
            if (string.Equals(parts[i].Trim(), role, StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
        }
        return false;
    }

    public bool IsIT
    {
        get { return HasRole("IT"); }
    }

    public bool IsHR
    {
        get { return HasRole("HR"); }
    }

    public string FirstName
    {
        get
        {
            string n = DisplayName == null ? "" : DisplayName.Trim();
            int space = n.IndexOf(' ');
            if (space > 0)
            {
                return n.Substring(0, space);
            }
            return n;
        }
    }

    private static string Clean(string s)
    {
        if (s == null)
        {
            return "";
        }
        return s.Replace("|", " ").Replace("\r", " ").Replace("\n", " ");
    }

    public string ToUserData()
    {
        return Clean(DisplayName) + "|" + Clean(Email) + "|" + Clean(Department) + "|" + Clean(Title) + "|"
            + Clean(Roles) + "|" + EmployeeId.ToString() + "|" + Clean(Source);
    }

    public static IntranetUser FromUserData(string userName, string data)
    {
        IntranetUser u = new IntranetUser();
        u.UserName = userName;
        u.DisplayName = userName;
        if (string.IsNullOrEmpty(data))
        {
            return u;
        }
        string[] p = data.Split('|');
        if (p.Length > 0 && p[0].Length > 0)
        {
            u.DisplayName = p[0];
        }
        if (p.Length > 1)
        {
            u.Email = p[1];
        }
        if (p.Length > 2)
        {
            u.Department = p[2];
        }
        if (p.Length > 3)
        {
            u.Title = p[3];
        }
        if (p.Length > 4)
        {
            u.Roles = p[4];
        }
        if (p.Length > 5)
        {
            int id;
            if (int.TryParse(p[5], out id))
            {
                u.EmployeeId = id;
            }
        }
        if (p.Length > 6)
        {
            u.Source = p[6];
        }
        return u;
    }

    // The user behind the current request, or null when nobody is signed in.
    public static IntranetUser Current
    {
        get
        {
            HttpContext ctx = HttpContext.Current;
            if (ctx == null || ctx.User == null || ctx.User.Identity == null || !ctx.User.Identity.IsAuthenticated)
            {
                return null;
            }
            IntranetUser cached = ctx.Items["IntranetUser"] as IntranetUser;
            if (cached != null)
            {
                return cached;
            }
            IntranetUser u;
            FormsIdentity fid = ctx.User.Identity as FormsIdentity;
            if (fid != null && fid.Ticket != null)
            {
                u = FromUserData(fid.Name, fid.Ticket.UserData);
            }
            else
            {
                u = FromUserData(ctx.User.Identity.Name, "");
            }
            ctx.Items["IntranetUser"] = u;
            return u;
        }
    }

    // Same as Current but never null, for pages that only need something to display.
    public static IntranetUser CurrentOrGuest
    {
        get
        {
            IntranetUser u = Current;
            if (u == null)
            {
                u = new IntranetUser();
                u.UserName = "guest";
                u.DisplayName = "Guest";
            }
            return u;
        }
    }

    private static bool InAnyGroup(List<string> groups, string configured)
    {
        if (groups == null || string.IsNullOrEmpty(configured))
        {
            return false;
        }
        string[] wanted = configured.Split(';');
        for (int i = 0; i < wanted.Length; i++)
        {
            string w = wanted[i].Trim();
            if (w.Length == 0)
            {
                continue;
            }
            for (int j = 0; j < groups.Count; j++)
            {
                if (string.Equals(groups[j], w, StringComparison.OrdinalIgnoreCase))
                {
                    return true;
                }
            }
        }
        return false;
    }

    // Builds the profile for a domain account after a successful sign-in.
    public static IntranetUser FromDirectory(string sam)
    {
        IntranetUser u = new IntranetUser();
        u.UserName = sam;
        u.DisplayName = sam;
        u.Source = "AD";

        List<string> groups = new List<string>();
        DirectoryPerson p = AdDirectory.FindBySam(sam);
        if (p != null)
        {
            if (p.Name.Length > 0)
            {
                u.DisplayName = p.Name;
            }
            u.Email = p.Email;
            u.Department = p.Department;
            u.Title = p.Title;
            groups = p.Groups;
        }

        Employee e = null;
        if (u.Email.Length > 0)
        {
            e = SiteData.FindByEmail(u.Email);
        }
        if (e == null)
        {
            e = SiteData.FindBySam(sam);
        }
        if (e != null)
        {
            u.EmployeeId = e.Id;
            if (u.DisplayName == sam)
            {
                u.DisplayName = e.Name;
            }
            if (u.Email.Length == 0)
            {
                u.Email = e.Email;
            }
            if (u.Department.Length == 0)
            {
                u.Department = e.Department;
            }
            if (u.Title.Length == 0)
            {
                u.Title = e.Title;
            }
        }

        List<string> roles = new List<string>();
        if (InAnyGroup(groups, SiteData.Setting("ITGroups", "")) || string.Equals(u.Department, "Information Technology", StringComparison.OrdinalIgnoreCase))
        {
            roles.Add("IT");
        }
        if (InAnyGroup(groups, SiteData.Setting("HRGroups", "")) || string.Equals(u.Department, "Human Resources", StringComparison.OrdinalIgnoreCase))
        {
            roles.Add("HR");
        }
        u.Roles = string.Join(",", roles.ToArray());
        return u;
    }

    // Issues the sign-in cookie for this user.
    public void SignIn(HttpResponse response, bool remember)
    {
        int minutes = (int)FormsAuthentication.Timeout.TotalMinutes;
        FormsAuthenticationTicket ticket = new FormsAuthenticationTicket(
            1,
            UserName,
            DateTime.Now,
            DateTime.Now.AddMinutes(minutes),
            remember,
            ToUserData(),
            FormsAuthentication.FormsCookiePath);

        HttpCookie cookie = new HttpCookie(FormsAuthentication.FormsCookieName, FormsAuthentication.Encrypt(ticket));
        cookie.Path = FormsAuthentication.FormsCookiePath;
        if (remember)
        {
            cookie.Expires = ticket.Expiration;
        }
        response.Cookies.Add(cookie);
    }
}

/// <summary>
/// A local (non-domain) account from App_Data\localusers.xml.
/// </summary>
public class LocalUser
{
    public string Name { get; set; }
    public string DisplayName { get; set; }
    public string Email { get; set; }
    public string Roles { get; set; }
    public string PasswordSha1 { get; set; }
    public bool Enabled { get; set; }
}

/// <summary>
/// Local accounts used when the domain cannot be reached, and for the built-in site administrator.
/// </summary>
public static class LocalUsers
{
    public static LocalUser Find(string name)
    {
        if (string.IsNullOrEmpty(name))
        {
            return null;
        }
        string path = SiteData.DataPath("localusers.xml");
        if (!File.Exists(path))
        {
            return null;
        }
        try
        {
            XmlDocument doc = new XmlDocument();
            doc.Load(path);
            XmlNodeList nodes = doc.SelectNodes("/localUsers/user");
            foreach (XmlNode n in nodes)
            {
                XmlElement el = n as XmlElement;
                if (el == null)
                {
                    continue;
                }
                if (string.Equals(el.GetAttribute("name"), name, StringComparison.OrdinalIgnoreCase))
                {
                    LocalUser u = new LocalUser();
                    u.Name = el.GetAttribute("name");
                    u.DisplayName = el.GetAttribute("displayName");
                    u.Email = el.GetAttribute("email");
                    u.Roles = el.GetAttribute("roles");
                    u.PasswordSha1 = el.GetAttribute("passwordSha1");
                    u.Enabled = !string.Equals(el.GetAttribute("enabled"), "false", StringComparison.OrdinalIgnoreCase);
                    return u;
                }
            }
        }
        catch (Exception ex)
        {
            AppLog.Write("auth", "Could not read localusers.xml: " + ex.Message);
        }
        return null;
    }

    public static string Sha1Hex(string text)
    {
        if (text == null)
        {
            text = "";
        }
        byte[] hash;
        using (SHA1 sha = SHA1.Create())
        {
            hash = sha.ComputeHash(Encoding.UTF8.GetBytes(text));
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < hash.Length; i++)
        {
            sb.Append(hash[i].ToString("x2"));
        }
        return sb.ToString();
    }

    public static bool CheckPassword(LocalUser user, string password)
    {
        if (user == null || !user.Enabled || string.IsNullOrEmpty(user.PasswordSha1))
        {
            return false;
        }
        return string.Equals(Sha1Hex(password), user.PasswordSha1, StringComparison.OrdinalIgnoreCase);
    }

    public static IntranetUser ToIntranetUser(LocalUser user)
    {
        IntranetUser u = new IntranetUser();
        u.UserName = user.Name;
        u.DisplayName = string.IsNullOrEmpty(user.DisplayName) ? user.Name : user.DisplayName;
        u.Email = user.Email == null ? "" : user.Email;
        u.Roles = user.Roles == null ? "" : user.Roles;
        u.Department = "Information Technology";
        u.Title = "Local account";
        u.Source = "Local";
        return u;
    }
}
