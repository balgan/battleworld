using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Xml;

public class Announcement
{
    public int Id { get; set; }
    public string Title { get; set; }
    public string Author { get; set; }
    public string Category { get; set; }
    public string Body { get; set; }
    public DateTime Posted { get; set; }
    public bool Pinned { get; set; }

    public Announcement()
    {
        Title = "";
        Author = "";
        Category = "";
        Body = "";
        Posted = DateTime.Now;
    }
}

/// <summary>
/// Company announcements shown on the home page, kept in App_Data\announcements.xml.
/// The body is stored and shown as HTML so that HR and IT can format their posts.
/// </summary>
public static class AnnouncementStore
{
    private static readonly object Sync = new object();

    public static readonly string[] Categories = new string[]
    {
        "Company", "HR & Benefits", "IT", "Facilities", "Security", "Social"
    };

    private static string FilePath
    {
        get { return SiteData.DataPath("announcements.xml"); }
    }

    private static string FillPlaceholders(string text)
    {
        if (string.IsNullOrEmpty(text))
        {
            return "";
        }
        int year = DateTime.Today.Year;
        return text
            .Replace("{company}", SiteData.CompanyName)
            .Replace("{intranet}", SiteData.IntranetName)
            .Replace("{lob_app}", SiteData.LobApp)
            .Replace("{hq_city}", SiteData.HqCity)
            .Replace("{helpdesk_email}", SiteData.HelpdeskEmail)
            .Replace("{year}", year.ToString(CultureInfo.InvariantCulture))
            .Replace("{next_year}", (year + 1).ToString(CultureInfo.InvariantCulture));
    }

    private static XmlDocument LoadDoc()
    {
        XmlDocument doc = new XmlDocument();
        string path = FilePath;
        if (File.Exists(path))
        {
            doc.Load(path);
        }
        if (doc.DocumentElement == null)
        {
            doc.LoadXml("<?xml version=\"1.0\" encoding=\"utf-8\"?><announcements nextId=\"1\" />");
        }

        // Starter posts ship with a relative age and placeholders; turn them into real posts the first time through.
        bool changed = false;
        int index = 0;
        List<XmlElement> starters = new List<XmlElement>();
        XmlNodeList nodes = doc.DocumentElement.SelectNodes("announcement");
        foreach (XmlNode n in nodes)
        {
            XmlElement candidate = n as XmlElement;
            if (candidate != null && candidate.HasAttribute("seedDaysAgo"))
            {
                starters.Add(candidate);
            }
        }
        for (int i = 0; i < starters.Count; i++)
        {
            XmlElement el = starters[i];
            int daysAgo = StoreUtil.ParseInt(el.GetAttribute("seedDaysAgo"), 1);
            DateTime posted = DateTime.Today.AddDays(-daysAgo).AddHours(9).AddMinutes(5 + (index * 13) % 50);
            el.SetAttribute("posted", posted.ToString("s", CultureInfo.InvariantCulture));
            el.RemoveAttribute("seedDaysAgo");

            XmlElement title = el.SelectSingleNode("title") as XmlElement;
            if (title != null)
            {
                title.InnerText = FillPlaceholders(title.InnerText);
            }
            XmlElement body = el.SelectSingleNode("body") as XmlElement;
            if (body != null)
            {
                body.InnerText = FillPlaceholders(body.InnerText);
            }
            index++;
            changed = true;
        }
        if (changed && SiteData.Root.Count > 0)
        {
            try
            {
                StoreUtil.Save(doc, path);
            }
            catch (Exception ex)
            {
                AppLog.Write("announcements", "Could not write announcements.xml: " + ex.Message);
            }
        }
        return doc;
    }

    private static int Order(Announcement a, Announcement b)
    {
        if (a.Pinned != b.Pinned)
        {
            return a.Pinned ? -1 : 1;
        }
        int c = b.Posted.CompareTo(a.Posted);
        if (c != 0)
        {
            return c;
        }
        return b.Id.CompareTo(a.Id);
    }

    public static List<Announcement> All()
    {
        List<Announcement> list = new List<Announcement>();
        lock (Sync)
        {
            XmlDocument doc = LoadDoc();
            XmlNodeList nodes = doc.DocumentElement.SelectNodes("announcement");
            foreach (XmlNode n in nodes)
            {
                XmlElement el = n as XmlElement;
                if (el == null)
                {
                    continue;
                }
                Announcement a = new Announcement();
                a.Id = StoreUtil.ParseInt(el.GetAttribute("id"), 0);
                a.Author = el.GetAttribute("author");
                a.Category = el.GetAttribute("category");
                a.Pinned = string.Equals(el.GetAttribute("pinned"), "true", StringComparison.OrdinalIgnoreCase);
                a.Posted = StoreUtil.ParseDate(el.GetAttribute("posted"));
                a.Title = StoreUtil.ChildText(el, "title");
                a.Body = StoreUtil.ChildText(el, "body");
                list.Add(a);
            }
        }
        list.Sort(Order);
        return list;
    }

    public static int Add(string title, string body, string author, string category, bool pinned)
    {
        int id;
        lock (Sync)
        {
            XmlDocument doc = LoadDoc();
            XmlElement root = doc.DocumentElement;
            id = StoreUtil.ParseInt(root.GetAttribute("nextId"), 1);
            root.SetAttribute("nextId", (id + 1).ToString(CultureInfo.InvariantCulture));

            XmlElement el = doc.CreateElement("announcement");
            el.SetAttribute("id", id.ToString(CultureInfo.InvariantCulture));
            el.SetAttribute("author", StoreUtil.Tidy(author));
            el.SetAttribute("category", StoreUtil.Tidy(category));
            el.SetAttribute("pinned", pinned ? "true" : "false");
            el.SetAttribute("posted", DateTime.Now.ToString("s", CultureInfo.InvariantCulture));

            XmlElement t = doc.CreateElement("title");
            t.InnerText = StoreUtil.Tidy(title);
            el.AppendChild(t);

            XmlElement b = doc.CreateElement("body");
            b.InnerText = StoreUtil.Tidy(body);
            el.AppendChild(b);

            root.AppendChild(el);
            StoreUtil.Save(doc, FilePath);
        }
        return id;
    }

    public static bool Delete(int id)
    {
        lock (Sync)
        {
            XmlDocument doc = LoadDoc();
            XmlNodeList nodes = doc.DocumentElement.SelectNodes("announcement");
            foreach (XmlNode n in nodes)
            {
                XmlElement el = n as XmlElement;
                if (el != null && StoreUtil.ParseInt(el.GetAttribute("id"), 0) == id)
                {
                    doc.DocumentElement.RemoveChild(el);
                    StoreUtil.Save(doc, FilePath);
                    return true;
                }
            }
        }
        return false;
    }
}
