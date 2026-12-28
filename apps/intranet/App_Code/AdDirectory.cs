using System;
using System.Collections.Generic;
using System.DirectoryServices;
using System.Text;
using System.Web.Configuration;

/// <summary>
/// A directory entry as returned by Active Directory.
/// </summary>
public class DirectoryPerson
{
    public string Sam { get; set; }
    public string Name { get; set; }
    public string Title { get; set; }
    public string Department { get; set; }
    public string Email { get; set; }
    public string Phone { get; set; }
    public string Office { get; set; }
    public string Description { get; set; }
    public string DistinguishedName { get; set; }
    public string PasswordLastSet { get; set; }
    public string LastLogon { get; set; }
    public string Created { get; set; }
    public string AccountFlags { get; set; }
    public List<string> Groups { get; set; }

    public DirectoryPerson()
    {
        Sam = "";
        Name = "";
        Title = "";
        Department = "";
        Email = "";
        Phone = "";
        Office = "";
        Description = "";
        DistinguishedName = "";
        PasswordLastSet = "";
        LastLogon = "";
        Created = "";
        AccountFlags = "";
        Groups = new List<string>();
    }
}

/// <summary>
/// Active Directory lookups for the staff directory and sign-in.
/// </summary>
public static class AdDirectory
{
    private static readonly string[] Props = new string[]
    {
        "sAMAccountName", "displayName", "cn", "title", "department", "mail", "telephoneNumber",
        "physicalDeliveryOfficeName", "description", "memberOf", "distinguishedName",
        "pwdLastSet", "lastLogonTimestamp", "whenCreated", "userAccountControl"
    };

    private static string Setting(string key)
    {
        string v = WebConfigurationManager.AppSettings[key];
        if (v == null)
        {
            return "";
        }
        return v;
    }

    public static string LdapPath
    {
        get { return Setting("LdapPath"); }
    }

    public static string BindUser
    {
        get
        {
            string user = Setting("LdapBindUser");
            if (user.StartsWith("__"))
            {
                return "";
            }
            return user;
        }
    }

    // Staff directory search. Service and admin accounts are left out of the results.
    public static List<DirectoryPerson> Search(string term)
    {
        string people = "(objectCategory=person)(objectClass=user)(!(sAMAccountName=svc_*))(!(sAMAccountName=adm-*))";
        string filter = "(|"
            + "(&" + people + "(displayName=*" + term + "*))"
            + "(&" + people + "(cn=*" + term + "*))"
            + "(&" + people + "(mail=*" + term + "*))"
            + ")";
        return RunSearch(filter, 500);
    }

    public static DirectoryPerson FindBySam(string sam)
    {
        if (string.IsNullOrEmpty(sam))
        {
            return null;
        }
        try
        {
            List<DirectoryPerson> found = RunSearch("(&(objectCategory=person)(objectClass=user)(sAMAccountName=" + Escape(sam) + "))", 5);
            if (found.Count > 0)
            {
                return found[0];
            }
        }
        catch (Exception ex)
        {
            AppLog.Write("ldap", "Account lookup failed for " + sam + ": " + ex.Message);
        }
        return null;
    }

    // Finds the directory account that belongs to a member of staff (by mail address, then by name).
    public static DirectoryPerson FindForEmployee(Employee e)
    {
        if (e == null)
        {
            return null;
        }
        try
        {
            string filter = "(&(objectCategory=person)(objectClass=user)(|(mail=" + Escape(e.Email) + ")(displayName=" + Escape(e.Name) + ")(cn=" + Escape(e.Name) + ")))";
            List<DirectoryPerson> found = RunSearch(filter, 5);
            if (found.Count > 0)
            {
                return found[0];
            }
        }
        catch (Exception ex)
        {
            AppLog.Write("ldap", "Account lookup failed for " + e.Name + ": " + ex.Message);
        }
        return FindBySam(e.Sam);
    }

    public static string Escape(string s)
    {
        if (s == null)
        {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < s.Length; i++)
        {
            char c = s[i];
            switch (c)
            {
                case '\\':
                    sb.Append("\\5c");
                    break;
                case '*':
                    sb.Append("\\2a");
                    break;
                case '(':
                    sb.Append("\\28");
                    break;
                case ')':
                    sb.Append("\\29");
                    break;
                case '\0':
                    sb.Append("\\00");
                    break;
                default:
                    sb.Append(c);
                    break;
            }
        }
        return sb.ToString();
    }

    private static List<DirectoryPerson> RunSearch(string filter, int limit)
    {
        string path = Setting("LdapPath");
        string user = BindUser;
        string pass = Setting("LdapBindPassword");

        if (user.Length > 0)
        {
            try
            {
                DirectoryEntry bound = new DirectoryEntry(path, user, pass, AuthenticationTypes.Secure);
                return ExecuteSearch(bound, filter, limit);
            }
            catch (System.Runtime.InteropServices.COMException ex)
            {
                // Bind account rejected or DC not answering on that path: fall through to the pool identity.
                AppLog.Write("ldap", "Bind as " + user + " failed (" + ex.Message.Trim() + "), retrying as the application pool identity");
            }
        }

        DirectoryEntry root = new DirectoryEntry(path);
        return ExecuteSearch(root, filter, limit);
    }

    private static List<DirectoryPerson> ExecuteSearch(DirectoryEntry root, string filter, int limit)
    {
        List<DirectoryPerson> list = new List<DirectoryPerson>();
        try
        {
            DirectorySearcher searcher = new DirectorySearcher(root);
            try
            {
                searcher.Filter = filter;
                searcher.SearchScope = SearchScope.Subtree;
                searcher.SizeLimit = limit;
                for (int i = 0; i < Props.Length; i++)
                {
                    searcher.PropertiesToLoad.Add(Props[i]);
                }
                SearchResultCollection results = searcher.FindAll();
                try
                {
                    foreach (SearchResult r in results)
                    {
                        list.Add(ToPerson(r));
                    }
                }
                finally
                {
                    results.Dispose();
                }
            }
            finally
            {
                searcher.Dispose();
            }
        }
        finally
        {
            root.Dispose();
        }
        return list;
    }

    private static string Prop(SearchResult r, string name)
    {
        if (!r.Properties.Contains(name))
        {
            return "";
        }
        ResultPropertyValueCollection values = r.Properties[name];
        if (values == null || values.Count == 0 || values[0] == null)
        {
            return "";
        }
        return Convert.ToString(values[0]);
    }

    private static string FileTimeProp(SearchResult r, string name)
    {
        if (!r.Properties.Contains(name) || r.Properties[name].Count == 0)
        {
            return "";
        }
        try
        {
            long ticks = Convert.ToInt64(r.Properties[name][0]);
            if (ticks <= 0)
            {
                return "";
            }
            return DateTime.FromFileTime(ticks).ToString("yyyy-MM-dd HH:mm");
        }
        catch (Exception)
        {
            return "";
        }
    }

    private static string GroupName(string dn)
    {
        if (string.IsNullOrEmpty(dn))
        {
            return "";
        }
        string name = dn;
        if (name.StartsWith("CN=", StringComparison.OrdinalIgnoreCase))
        {
            name = name.Substring(3);
        }
        int comma = name.IndexOf(',');
        if (comma > 0)
        {
            name = name.Substring(0, comma);
        }
        return name.Replace("\\", "");
    }

    private static DirectoryPerson ToPerson(SearchResult r)
    {
        DirectoryPerson p = new DirectoryPerson();
        p.Sam = Prop(r, "sAMAccountName");
        p.Name = Prop(r, "displayName");
        if (p.Name.Length == 0)
        {
            p.Name = Prop(r, "cn");
        }
        p.Title = Prop(r, "title");
        p.Department = Prop(r, "department");
        p.Email = Prop(r, "mail");
        p.Phone = Prop(r, "telephoneNumber");
        p.Office = Prop(r, "physicalDeliveryOfficeName");
        p.Description = Prop(r, "description");
        p.DistinguishedName = Prop(r, "distinguishedName");
        p.PasswordLastSet = FileTimeProp(r, "pwdLastSet");
        p.LastLogon = FileTimeProp(r, "lastLogonTimestamp");

        if (r.Properties.Contains("whenCreated") && r.Properties["whenCreated"].Count > 0)
        {
            try
            {
                p.Created = Convert.ToDateTime(r.Properties["whenCreated"][0]).ToString("yyyy-MM-dd");
            }
            catch (Exception)
            {
                p.Created = "";
            }
        }

        if (r.Properties.Contains("memberOf"))
        {
            ResultPropertyValueCollection groups = r.Properties["memberOf"];
            for (int i = 0; i < groups.Count; i++)
            {
                string g = GroupName(Convert.ToString(groups[i]));
                if (g.Length > 0)
                {
                    p.Groups.Add(g);
                }
            }
            p.Groups.Sort();
        }

        if (r.Properties.Contains("userAccountControl") && r.Properties["userAccountControl"].Count > 0)
        {
            try
            {
                int uac = Convert.ToInt32(r.Properties["userAccountControl"][0]);
                List<string> flags = new List<string>();
                flags.Add((uac & 0x2) != 0 ? "Disabled" : "Enabled");
                if ((uac & 0x10) != 0)
                {
                    flags.Add("Locked out");
                }
                if ((uac & 0x10000) != 0)
                {
                    flags.Add("Password never expires");
                }
                if ((uac & 0x400000) != 0)
                {
                    flags.Add("Kerberos pre-authentication not required");
                }
                p.AccountFlags = string.Join(", ", flags.ToArray());
            }
            catch (Exception)
            {
                p.AccountFlags = "";
            }
        }
        return p;
    }
}
