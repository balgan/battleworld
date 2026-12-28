using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using System.Web;
using System.Web.Configuration;
using System.Web.Hosting;
using System.Web.Script.Serialization;

/// <summary>
/// One member of staff as published in the company data file.
/// </summary>
public class Employee
{
    public int Id { get; set; }
    public string First { get; set; }
    public string Last { get; set; }
    public string Name { get; set; }
    public string Email { get; set; }
    public string Title { get; set; }
    public string Department { get; set; }
    public string Phone { get; set; }
    public string Office { get; set; }
    public string Bio { get; set; }
    public string Sam { get; set; }
    public int ManagerId { get; set; }
    public bool IsExecutive { get; set; }
    public bool HasHired { get; set; }
    public DateTime Hired { get; set; }

    public Employee()
    {
        First = "";
        Last = "";
        Name = "";
        Email = "";
        Title = "";
        Department = "";
        Phone = "";
        Office = "";
        Bio = "";
        Sam = "";
        Hired = DateTime.MinValue;
    }

    public int YearsOfService(DateTime onDate)
    {
        if (!HasHired)
        {
            return 0;
        }
        int years = onDate.Year - Hired.Year;
        if (onDate.Month < Hired.Month || (onDate.Month == Hired.Month && onDate.Day < Hired.Day))
        {
            years = years - 1;
        }
        if (years < 0)
        {
            years = 0;
        }
        return years;
    }
}

/// <summary>
/// Helpers for walking the object graph produced by JavaScriptSerializer.DeserializeObject.
/// </summary>
public static class JsonUtil
{
    public static object Get(object root, string path)
    {
        object cur = root;
        string[] parts = path.Split('.');
        for (int i = 0; i < parts.Length; i++)
        {
            Dictionary<string, object> d = cur as Dictionary<string, object>;
            if (d == null)
            {
                return null;
            }
            object next;
            if (!d.TryGetValue(parts[i], out next))
            {
                return null;
            }
            cur = next;
        }
        return cur;
    }

    public static string Str(object root, string path, string def)
    {
        object o = Get(root, path);
        if (o == null)
        {
            return def;
        }
        string s = Convert.ToString(o, CultureInfo.InvariantCulture);
        if (string.IsNullOrEmpty(s))
        {
            return def;
        }
        return s;
    }

    public static int Int(object root, string path, int def)
    {
        object o = Get(root, path);
        if (o == null)
        {
            return def;
        }
        try
        {
            return Convert.ToInt32(o, CultureInfo.InvariantCulture);
        }
        catch (Exception)
        {
            return def;
        }
    }

    public static bool Bool(object root, string path, bool def)
    {
        object o = Get(root, path);
        if (o == null)
        {
            return def;
        }
        try
        {
            return Convert.ToBoolean(o, CultureInfo.InvariantCulture);
        }
        catch (Exception)
        {
            return def;
        }
    }

    public static List<object> Items(object root, string path)
    {
        List<object> list = new List<object>();
        object o = Get(root, path);
        if (o == null || o is string || o is Dictionary<string, object>)
        {
            return list;
        }
        IEnumerable en = o as IEnumerable;
        if (en == null)
        {
            return list;
        }
        foreach (object item in en)
        {
            list.Add(item);
        }
        return list;
    }
}

/// <summary>
/// Company profile, theme and staff list, read from App_Data\site.json and cached until the file changes.
/// </summary>
public static class SiteData
{
    private static readonly object Sync = new object();
    private static Dictionary<string, object> _root = new Dictionary<string, object>();
    private static List<Employee> _employees = new List<Employee>();
    private static DateTime _stamp = DateTime.MinValue;
    private static bool _loaded = false;

    public static string DataPath(string file)
    {
        return Path.Combine(HostingEnvironment.MapPath("~/App_Data"), file);
    }

    public static string Setting(string key, string def)
    {
        string v = WebConfigurationManager.AppSettings[key];
        if (string.IsNullOrEmpty(v))
        {
            return def;
        }
        return v;
    }

    private static void EnsureLoaded()
    {
        string path = DataPath("site.json");
        DateTime stamp = DateTime.MinValue;
        if (File.Exists(path))
        {
            stamp = File.GetLastWriteTimeUtc(path);
        }
        if (_loaded && stamp == _stamp)
        {
            return;
        }
        lock (Sync)
        {
            if (_loaded && stamp == _stamp)
            {
                return;
            }
            Dictionary<string, object> root = new Dictionary<string, object>();
            List<Employee> emps = new List<Employee>();
            try
            {
                if (File.Exists(path))
                {
                    JavaScriptSerializer ser = new JavaScriptSerializer();
                    ser.MaxJsonLength = Int32.MaxValue;
                    object parsed = ser.DeserializeObject(File.ReadAllText(path, Encoding.UTF8));
                    Dictionary<string, object> d = parsed as Dictionary<string, object>;
                    if (d != null)
                    {
                        root = d;
                    }
                    List<object> raw = JsonUtil.Items(root, "employees");
                    Dictionary<string, bool> usedSams = new Dictionary<string, bool>(StringComparer.OrdinalIgnoreCase);
                    for (int i = 0; i < raw.Count; i++)
                    {
                        Employee emp = ReadEmployee(raw[i]);
                        if (emp.Sam.Length == 0)
                        {
                            emp.Sam = UniqueSam(DeriveSam(emp.First, emp.Last), usedSams);
                        }
                        usedSams[emp.Sam] = true;
                        emps.Add(emp);
                    }
                }
            }
            catch (Exception ex)
            {
                AppLog.Write("site", "Could not read site.json: " + ex.Message);
            }
            _root = root;
            _employees = emps;
            _stamp = stamp;
            _loaded = true;
        }
    }

    private static Employee ReadEmployee(object o)
    {
        Employee e = new Employee();
        e.Id = JsonUtil.Int(o, "id", 0);
        e.First = JsonUtil.Str(o, "first", "");
        e.Last = JsonUtil.Str(o, "last", "");
        e.Name = JsonUtil.Str(o, "name", (e.First + " " + e.Last).Trim());
        e.Email = JsonUtil.Str(o, "email", "");
        e.Title = JsonUtil.Str(o, "title", "");
        e.Department = JsonUtil.Str(o, "department", "");
        e.Phone = JsonUtil.Str(o, "phone", "");
        e.Office = JsonUtil.Str(o, "office", "");
        e.Bio = JsonUtil.Str(o, "bio", "");
        e.ManagerId = JsonUtil.Int(o, "manager_id", 0);
        e.IsExecutive = JsonUtil.Bool(o, "is_executive", false);

        string hired = JsonUtil.Str(o, "hired", "");
        DateTime dt;
        if (DateTime.TryParseExact(hired, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out dt))
        {
            e.Hired = dt;
            e.HasHired = true;
        }

        // Left empty when the data file does not carry the sign-in name; the caller works it out.
        e.Sam = JsonUtil.Str(o, "sam", "");
        return e;
    }

    // Accounts are created in staff-number order; a second J Smith becomes jsmith2, a third jsmith3.
    private static string UniqueSam(string baseName, Dictionary<string, bool> used)
    {
        string sam = baseName;
        int n = 1;
        while (used.ContainsKey(sam))
        {
            n++;
            string stem = baseName.Length > 17 ? baseName.Substring(0, 17) : baseName;
            sam = stem + n.ToString(CultureInfo.InvariantCulture);
        }
        return sam;
    }

    private static string LettersOnly(string s)
    {
        StringBuilder sb = new StringBuilder();
        if (s == null)
        {
            return "";
        }
        string lower = s.ToLowerInvariant();
        for (int i = 0; i < lower.Length; i++)
        {
            char c = lower[i];
            if (c >= 'a' && c <= 'z')
            {
                sb.Append(c);
            }
        }
        return sb.ToString();
    }

    // Network sign-in names follow the first-initial + surname convention.
    public static string DeriveSam(string first, string last)
    {
        string f = LettersOnly(first);
        string l = LettersOnly(last);
        string s = (f.Length > 0 ? f.Substring(0, 1) : "") + l;
        if (s.Length > 18)
        {
            s = s.Substring(0, 18);
        }
        return s;
    }

    public static Dictionary<string, object> Root
    {
        get
        {
            EnsureLoaded();
            return _root;
        }
    }

    public static List<Employee> Employees
    {
        get
        {
            EnsureLoaded();
            return _employees;
        }
    }

    public static string CompanyName
    {
        get { return JsonUtil.Str(Root, "company.name", "Company"); }
    }

    public static string LegalName
    {
        get { return JsonUtil.Str(Root, "company.legal_name", CompanyName); }
    }

    public static string Tagline
    {
        get { return JsonUtil.Str(Root, "company.tagline", ""); }
    }

    public static string IntranetName
    {
        get { return JsonUtil.Str(Root, "profile.internal.intranet_name", CompanyName + " Intranet"); }
    }

    public static string LobApp
    {
        get { return JsonUtil.Str(Root, "profile.internal.lob_app", "the line-of-business system"); }
    }

    public static string HqCity
    {
        get { return JsonUtil.Str(Root, "company.hq.city", "head office"); }
    }

    public static string Url(string key)
    {
        return JsonUtil.Str(Root, "company.urls." + key, "");
    }

    public static string CompanyEmail(string key)
    {
        return JsonUtil.Str(Root, "company.emails." + key, "");
    }

    public static string HelpdeskEmail
    {
        get
        {
            string fromData = CompanyEmail("helpdesk");
            string configured = Setting("HelpdeskEmail", "");
            if (configured.Length > 0 && configured.IndexOf("battleworld.example", StringComparison.OrdinalIgnoreCase) < 0)
            {
                return configured;
            }
            if (fromData.Length > 0)
            {
                return fromData;
            }
            return configured;
        }
    }

    public static string FileServer
    {
        get { return Setting("FileServer", "\\\\fs01"); }
    }

    public static string Theme(string key, string def)
    {
        return JsonUtil.Str(Root, "company.theme." + key, def);
    }

    private static string ThemeColor(string key, string def)
    {
        string v = Theme(key, def).Trim();
        if (v.Length < 4 || v.Length > 9 || v[0] != '#')
        {
            return def;
        }
        return v;
    }

    private static string ThemeFont(string key, string def)
    {
        string v = Theme(key, def);
        if (v.IndexOf('<') >= 0 || v.IndexOf('}') >= 0 || v.IndexOf(';') >= 0)
        {
            return def;
        }
        return v;
    }

    public static string PrimaryColor
    {
        get { return ThemeColor("primary", "#1F4E79"); }
    }

    public static string SecondaryColor
    {
        get { return ThemeColor("secondary", "#16365C"); }
    }

    public static string AccentColor
    {
        get { return ThemeColor("accent", "#C9A227"); }
    }

    public static string BackgroundColor
    {
        get { return ThemeColor("background", "#F4F6F8"); }
    }

    // Inline style block carrying the company colours and fonts; site.css reads these as variables.
    public static string ThemeCss()
    {
        StringBuilder sb = new StringBuilder();
        sb.Append("<style type=\"text/css\">\n");
        sb.Append(":root {\n");
        sb.Append("  --bw-primary: " + PrimaryColor + ";\n");
        sb.Append("  --bw-secondary: " + SecondaryColor + ";\n");
        sb.Append("  --bw-accent: " + AccentColor + ";\n");
        sb.Append("  --bw-background: " + BackgroundColor + ";\n");
        sb.Append("  --bw-font-heading: " + ThemeFont("font_heading", "Georgia, 'Times New Roman', serif") + ";\n");
        sb.Append("  --bw-font-body: " + ThemeFont("font_body", "'Segoe UI', Tahoma, Arial, sans-serif") + ";\n");
        sb.Append("}\n");
        sb.Append("</style>");
        return sb.ToString();
    }

    public static string Initials()
    {
        string name = CompanyName;
        string[] words = name.Split(new char[] { ' ', '-', '&' }, StringSplitOptions.RemoveEmptyEntries);
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < words.Length && sb.Length < 2; i++)
        {
            char c = words[i][0];
            if (char.IsLetterOrDigit(c))
            {
                sb.Append(char.ToUpperInvariant(c));
            }
        }
        if (sb.Length == 0)
        {
            sb.Append("C");
        }
        return sb.ToString();
    }

    // Simple monogram logo drawn from the company name and theme colours.
    public static string LogoSvg(int size)
    {
        string initials = HttpUtility.HtmlEncode(Initials());
        string label = HttpUtility.HtmlAttributeEncode(CompanyName);
        StringBuilder sb = new StringBuilder();
        sb.Append("<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"" + size + "\" height=\"" + size + "\" viewBox=\"0 0 48 48\" role=\"img\" aria-label=\"" + label + "\">");
        sb.Append("<rect x=\"1\" y=\"1\" width=\"46\" height=\"46\" rx=\"7\" ry=\"7\" fill=\"" + PrimaryColor + "\" stroke=\"#ffffff\" stroke-width=\"2\" />");
        sb.Append("<path d=\"M1 34 L47 24 L47 40 Q47 47 40 47 L8 47 Q1 47 1 40 Z\" fill=\"" + SecondaryColor + "\" />");
        sb.Append("<rect x=\"9\" y=\"37\" width=\"30\" height=\"3\" fill=\"" + AccentColor + "\" />");
        sb.Append("<text x=\"24\" y=\"29\" text-anchor=\"middle\" font-family=\"Georgia, 'Times New Roman', serif\" font-size=\"20\" font-weight=\"bold\" fill=\"#ffffff\">" + initials + "</text>");
        sb.Append("</svg>");
        return sb.ToString();
    }

    public static Employee FindEmployee(int id)
    {
        List<Employee> list = Employees;
        for (int i = 0; i < list.Count; i++)
        {
            if (list[i].Id == id)
            {
                return list[i];
            }
        }
        return null;
    }

    public static Employee FindBySam(string sam)
    {
        if (string.IsNullOrEmpty(sam))
        {
            return null;
        }
        List<Employee> list = Employees;
        for (int i = 0; i < list.Count; i++)
        {
            if (string.Equals(list[i].Sam, sam, StringComparison.OrdinalIgnoreCase))
            {
                return list[i];
            }
        }
        return null;
    }

    public static Employee FindByEmail(string email)
    {
        if (string.IsNullOrEmpty(email))
        {
            return null;
        }
        List<Employee> list = Employees;
        for (int i = 0; i < list.Count; i++)
        {
            if (string.Equals(list[i].Email, email, StringComparison.OrdinalIgnoreCase))
            {
                return list[i];
            }
        }
        return null;
    }

    public static Employee FindByName(string name)
    {
        if (string.IsNullOrEmpty(name))
        {
            return null;
        }
        List<Employee> list = Employees;
        for (int i = 0; i < list.Count; i++)
        {
            if (string.Equals(list[i].Name, name, StringComparison.OrdinalIgnoreCase))
            {
                return list[i];
            }
        }
        return null;
    }

    public static List<Employee> DirectReports(int managerId)
    {
        List<Employee> result = new List<Employee>();
        List<Employee> list = Employees;
        for (int i = 0; i < list.Count; i++)
        {
            if (list[i].ManagerId == managerId && managerId != 0)
            {
                result.Add(list[i]);
            }
        }
        return result;
    }

    public static List<Employee> InDepartment(string department)
    {
        List<Employee> result = new List<Employee>();
        List<Employee> list = Employees;
        for (int i = 0; i < list.Count; i++)
        {
            if (string.Equals(list[i].Department, department, StringComparison.OrdinalIgnoreCase))
            {
                result.Add(list[i]);
            }
        }
        return result;
    }

    // Staff whose name, title, department or email contains the term (used when the directory service is offline).
    public static List<Employee> SearchEmployees(string term)
    {
        List<Employee> result = new List<Employee>();
        if (term == null)
        {
            term = "";
        }
        string t = term.Trim().Trim('*').ToLowerInvariant();
        List<Employee> list = Employees;
        for (int i = 0; i < list.Count; i++)
        {
            Employee e = list[i];
            if (t.Length == 0
                || e.Name.ToLowerInvariant().IndexOf(t) >= 0
                || e.Title.ToLowerInvariant().IndexOf(t) >= 0
                || e.Department.ToLowerInvariant().IndexOf(t) >= 0
                || e.Email.ToLowerInvariant().IndexOf(t) >= 0)
            {
                result.Add(e);
            }
        }
        return result;
    }

    public static List<string> Departments()
    {
        List<string> names = new List<string>();
        List<object> raw = JsonUtil.Items(Root, "profile.departments");
        for (int i = 0; i < raw.Count; i++)
        {
            string n = JsonUtil.Str(raw[i], "name", "");
            if (n.Length > 0 && !names.Contains(n))
            {
                names.Add(n);
            }
        }
        List<Employee> list = Employees;
        for (int i = 0; i < list.Count; i++)
        {
            if (list[i].Department.Length > 0 && !names.Contains(list[i].Department))
            {
                names.Add(list[i].Department);
            }
        }
        return names;
    }

    // Name of the department file share on the file server ("" when the department has none).
    public static string ShareFor(string department)
    {
        List<object> raw = JsonUtil.Items(Root, "profile.departments");
        for (int i = 0; i < raw.Count; i++)
        {
            if (string.Equals(JsonUtil.Str(raw[i], "name", ""), department, StringComparison.OrdinalIgnoreCase))
            {
                return JsonUtil.Str(raw[i], "share", "");
            }
        }
        return "";
    }

    public static List<string> Shares()
    {
        List<string> shares = new List<string>();
        List<object> raw = JsonUtil.Items(Root, "profile.departments");
        for (int i = 0; i < raw.Count; i++)
        {
            string s = JsonUtil.Str(raw[i], "share", "");
            if (s.Length > 0 && !shares.Contains(s))
            {
                shares.Add(s);
            }
        }
        return shares;
    }

    public static int CompareByName(Employee a, Employee b)
    {
        int c = string.Compare(a.Last, b.Last, StringComparison.OrdinalIgnoreCase);
        if (c != 0)
        {
            return c;
        }
        return string.Compare(a.First, b.First, StringComparison.OrdinalIgnoreCase);
    }
}
