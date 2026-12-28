using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using System.Xml;

/// <summary>
/// Shared helpers for the XML data files under App_Data.
/// </summary>
public static class StoreUtil
{
    // Writes the document in one go so a failed save never leaves a half-written file behind.
    public static void Save(XmlDocument doc, string path)
    {
        MemoryStream ms = new MemoryStream();
        doc.Save(ms);
        File.WriteAllBytes(path, ms.ToArray());
    }

    // Drops control characters that cannot be stored in XML.
    public static string Tidy(string s)
    {
        if (s == null)
        {
            return "";
        }
        StringBuilder sb = new StringBuilder(s.Length);
        for (int i = 0; i < s.Length; i++)
        {
            char c = s[i];
            if (c == '\uFFFE' || c == '\uFFFF')
            {
                continue;
            }
            if (c >= ' ' || c == '\t' || c == '\n' || c == '\r')
            {
                sb.Append(c);
            }
        }
        return sb.ToString();
    }

    public static int ParseInt(string s, int def)
    {
        int v;
        if (int.TryParse(s, NumberStyles.Integer, CultureInfo.InvariantCulture, out v))
        {
            return v;
        }
        return def;
    }

    public static DateTime ParseDate(string s)
    {
        DateTime dt;
        if (DateTime.TryParse(s, CultureInfo.InvariantCulture, DateTimeStyles.None, out dt))
        {
            return dt;
        }
        return DateTime.MinValue;
    }

    public static string ChildText(XmlElement parent, string name)
    {
        XmlNode n = parent.SelectSingleNode(name);
        if (n == null)
        {
            return "";
        }
        return n.InnerText;
    }
}

public class TicketReply
{
    public string By { get; set; }
    public DateTime At { get; set; }
    public string Text { get; set; }
}

public class Ticket
{
    public int Id { get; set; }
    public string Owner { get; set; }
    public string OwnerName { get; set; }
    public string OwnerEmail { get; set; }
    public string Department { get; set; }
    public string Subject { get; set; }
    public string Category { get; set; }
    public string Urgency { get; set; }
    public string Status { get; set; }
    public string Description { get; set; }
    public DateTime Created { get; set; }
    public List<TicketReply> Replies { get; set; }

    public Ticket()
    {
        Owner = "";
        OwnerName = "";
        OwnerEmail = "";
        Department = "";
        Subject = "";
        Category = "";
        Urgency = "Normal";
        Status = "Open";
        Description = "";
        Created = DateTime.Now;
        Replies = new List<TicketReply>();
    }

    public bool IsOpen
    {
        get
        {
            return !string.Equals(Status, "Resolved", StringComparison.OrdinalIgnoreCase)
                && !string.Equals(Status, "Closed", StringComparison.OrdinalIgnoreCase);
        }
    }
}

/// <summary>
/// IT help desk tickets, kept in App_Data\tickets.xml.
/// </summary>
public static class TicketStore
{
    private static readonly object Sync = new object();

    public static readonly string[] Categories = new string[]
    {
        "Account & password", "Hardware", "Software", "Network & VPN", "Email", "Access request", "Security", "Other"
    };

    public static readonly string[] Urgencies = new string[] { "Low", "Normal", "High", "Critical" };

    public static readonly string[] Statuses = new string[] { "Open", "In progress", "Waiting on user", "Resolved", "Closed" };

    private static string FilePath
    {
        get { return SiteData.DataPath("tickets.xml"); }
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
            doc.LoadXml("<?xml version=\"1.0\" encoding=\"utf-8\"?><tickets nextId=\"1001\" />");
        }
        XmlElement root = doc.DocumentElement;
        if (root.GetAttribute("seeded") != "true" && root.SelectNodes("ticket").Count == 0)
        {
            if (Seed(doc))
            {
                try
                {
                    StoreUtil.Save(doc, path);
                }
                catch (Exception ex)
                {
                    AppLog.Write("helpdesk", "Could not write tickets.xml: " + ex.Message);
                }
            }
        }
        return doc;
    }

    private static XmlElement AppendTicket(XmlDocument doc, Ticket t)
    {
        XmlElement root = doc.DocumentElement;
        int next = StoreUtil.ParseInt(root.GetAttribute("nextId"), 1001);
        t.Id = next;
        root.SetAttribute("nextId", (next + 1).ToString(CultureInfo.InvariantCulture));

        XmlElement el = doc.CreateElement("ticket");
        el.SetAttribute("id", t.Id.ToString(CultureInfo.InvariantCulture));
        el.SetAttribute("owner", StoreUtil.Tidy(t.Owner));
        el.SetAttribute("ownerName", StoreUtil.Tidy(t.OwnerName));
        el.SetAttribute("ownerEmail", StoreUtil.Tidy(t.OwnerEmail));
        el.SetAttribute("department", StoreUtil.Tidy(t.Department));
        el.SetAttribute("category", StoreUtil.Tidy(t.Category));
        el.SetAttribute("urgency", StoreUtil.Tidy(t.Urgency));
        el.SetAttribute("status", StoreUtil.Tidy(t.Status));
        el.SetAttribute("created", t.Created.ToString("s", CultureInfo.InvariantCulture));

        XmlElement subject = doc.CreateElement("subject");
        subject.InnerText = StoreUtil.Tidy(t.Subject);
        el.AppendChild(subject);

        XmlElement description = doc.CreateElement("description");
        description.InnerText = StoreUtil.Tidy(t.Description);
        el.AppendChild(description);

        root.AppendChild(el);
        return el;
    }

    private static void AppendReply(XmlDocument doc, XmlElement ticket, string by, DateTime at, string text)
    {
        XmlElement reply = doc.CreateElement("reply");
        reply.SetAttribute("by", StoreUtil.Tidy(by));
        reply.SetAttribute("at", at.ToString("s", CultureInfo.InvariantCulture));
        reply.InnerText = StoreUtil.Tidy(text);
        ticket.AppendChild(reply);
    }

    private static Ticket Read(XmlElement el)
    {
        Ticket t = new Ticket();
        t.Id = StoreUtil.ParseInt(el.GetAttribute("id"), 0);
        t.Owner = el.GetAttribute("owner");
        t.OwnerName = el.GetAttribute("ownerName");
        t.OwnerEmail = el.GetAttribute("ownerEmail");
        t.Department = el.GetAttribute("department");
        t.Category = el.GetAttribute("category");
        t.Urgency = el.GetAttribute("urgency");
        t.Status = el.GetAttribute("status");
        t.Created = StoreUtil.ParseDate(el.GetAttribute("created"));
        t.Subject = StoreUtil.ChildText(el, "subject");
        t.Description = StoreUtil.ChildText(el, "description");

        XmlNodeList replies = el.SelectNodes("reply");
        foreach (XmlNode n in replies)
        {
            XmlElement r = n as XmlElement;
            if (r == null)
            {
                continue;
            }
            TicketReply reply = new TicketReply();
            reply.By = r.GetAttribute("by");
            reply.At = StoreUtil.ParseDate(r.GetAttribute("at"));
            reply.Text = r.InnerText;
            t.Replies.Add(reply);
        }
        return t;
    }

    private static int NewestFirst(Ticket a, Ticket b)
    {
        int c = b.Created.CompareTo(a.Created);
        if (c != 0)
        {
            return c;
        }
        return b.Id.CompareTo(a.Id);
    }

    public static List<Ticket> All()
    {
        List<Ticket> list = new List<Ticket>();
        lock (Sync)
        {
            XmlDocument doc = LoadDoc();
            XmlNodeList nodes = doc.DocumentElement.SelectNodes("ticket");
            foreach (XmlNode n in nodes)
            {
                XmlElement el = n as XmlElement;
                if (el != null)
                {
                    list.Add(Read(el));
                }
            }
        }
        list.Sort(NewestFirst);
        return list;
    }

    public static List<Ticket> ForOwner(string owner)
    {
        List<Ticket> mine = new List<Ticket>();
        List<Ticket> all = All();
        for (int i = 0; i < all.Count; i++)
        {
            if (string.Equals(all[i].Owner, owner, StringComparison.OrdinalIgnoreCase))
            {
                mine.Add(all[i]);
            }
        }
        return mine;
    }

    public static Ticket Find(int id)
    {
        List<Ticket> all = All();
        for (int i = 0; i < all.Count; i++)
        {
            if (all[i].Id == id)
            {
                return all[i];
            }
        }
        return null;
    }

    public static int Add(Ticket t)
    {
        lock (Sync)
        {
            XmlDocument doc = LoadDoc();
            AppendTicket(doc, t);
            StoreUtil.Save(doc, FilePath);
        }
        return t.Id;
    }

    public static bool AddReply(int id, string by, string text, string newStatus)
    {
        lock (Sync)
        {
            XmlDocument doc = LoadDoc();
            XmlNodeList nodes = doc.DocumentElement.SelectNodes("ticket");
            foreach (XmlNode n in nodes)
            {
                XmlElement el = n as XmlElement;
                if (el == null || StoreUtil.ParseInt(el.GetAttribute("id"), 0) != id)
                {
                    continue;
                }
                if (!string.IsNullOrEmpty(text))
                {
                    AppendReply(doc, el, by, DateTime.Now, text);
                }
                if (!string.IsNullOrEmpty(newStatus))
                {
                    el.SetAttribute("status", StoreUtil.Tidy(newStatus));
                }
                StoreUtil.Save(doc, FilePath);
                return true;
            }
        }
        return false;
    }

    // First run: fill the queue with a handful of everyday tickets raised by real members of staff.
    private static bool Seed(XmlDocument doc)
    {
        List<Employee> all = SiteData.Employees;
        if (all.Count == 0)
        {
            return false;
        }

        List<Employee> staff = new List<Employee>();
        Employee helpDeskTech = null;
        Employee anyTech = null;
        for (int i = 0; i < all.Count; i++)
        {
            Employee e = all[i];
            if (string.Equals(e.Department, "Information Technology", StringComparison.OrdinalIgnoreCase))
            {
                if (e.IsExecutive)
                {
                    continue;
                }
                if (anyTech == null)
                {
                    anyTech = e;
                }
                if (helpDeskTech == null && e.Title.IndexOf("Help Desk", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    helpDeskTech = e;
                }
            }
            else if (!e.IsExecutive)
            {
                staff.Add(e);
            }
        }
        if (staff.Count == 0)
        {
            staff.AddRange(all);
        }

        string agent = "IT Help Desk";
        if (helpDeskTech != null)
        {
            agent = helpDeskTech.Name;
        }
        else if (anyTech != null)
        {
            agent = anyTech.Name;
        }

        string lob = SiteData.LobApp;
        string[][] seeds = new string[][]
        {
            new string[] { "Locked out after changing my password", "Account & password", "High", "Resolved", "9",
                "I changed my password this morning when Windows prompted me and now I cannot sign in to {lob} or my email on my phone. My desktop still works.",
                "Your account had locked from the old password saved on your phone. I have unlocked it. Please update the password in the mail app on the phone and it will stop happening." },
            new string[] { "Printer by the kitchen keeps jamming", "Hardware", "Low", "Open", "6",
                "The shared printer near the kitchen jams on every second job from tray 2. Tray 1 seems fine. Paper has been replaced twice.",
                "" },
            new string[] { "Need access to the {share} share", "Access request", "Normal", "Waiting on user", "5",
                "I have moved teams and need read and write access to {share}. My manager has approved it verbally.",
                "Happy to add you. We need the approval in writing first, please ask your manager to reply to this ticket or email the help desk." },
            new string[] { "{lob} very slow after lunch", "Software", "Normal", "In progress", "4",
                "Every day from about 1pm {lob} takes 20 to 30 seconds to open a record. Colleagues at the next desks see the same thing. Mornings are fine.",
                "Thanks, we are seeing the same pattern on the server. A scheduled job was moved to the middle of the day by mistake. We are moving it back tonight and will check tomorrow." },
            new string[] { "VPN drops every twenty minutes from home", "Network & VPN", "Normal", "Resolved", "12",
                "Working from home on Tuesdays and Thursdays. The VPN disconnects roughly every twenty minutes and I have to sign in again. Home broadband is otherwise stable.",
                "We pushed an updated VPN profile to your laptop. Please restart once while connected at the office so it installs. Closing this, reopen if it comes back." },
            new string[] { "Second monitor for new starter", "Hardware", "Normal", "In progress", "3",
                "We have a new starter joining the team on Monday. The desk has a dock but only one monitor. Could a second one be set up before they arrive?",
                "One has been ordered and should be here Friday. We will fit it the same afternoon." },
            new string[] { "Suspicious email asking me to confirm my mailbox", "Security", "High", "Open", "1",
                "I received an email this morning saying my mailbox is almost full and asking me to sign in to keep it active. The sender name is IT Support but the address is not ours. I have not clicked anything. Forwarding it as an attachment.",
                "" },
            new string[] { "Scans from the copier are not arriving", "Hardware", "Normal", "Resolved", "8",
                "Scan to folder from the main copier stopped working on Monday. The copier says the job was sent but nothing arrives in the scans folder.",
                "The scan account details on the copier were out of date after last month's change. I have re-entered them on the device and a test scan came through." },
            new string[] { "Request: add shared mailbox to Outlook", "Email", "Low", "Closed", "15",
                "Please could I be given access to the team shared mailbox so I can cover while a colleague is on leave for two weeks.",
                "Done. It will appear in Outlook automatically within an hour, no need to add it by hand." }
        };

        for (int i = 0; i < seeds.Length; i++)
        {
            string[] s = seeds[i];
            Employee owner = staff[(i * 7 + 3) % staff.Count];
            string share = SiteData.ShareFor(owner.Department);
            if (share.Length == 0)
            {
                share = "Shared";
            }
            string sharePath = SiteData.FileServer + "\\" + share;
            int daysAgo = StoreUtil.ParseInt(s[4], 1);

            Ticket t = new Ticket();
            t.Owner = owner.Sam;
            t.OwnerName = owner.Name;
            t.OwnerEmail = owner.Email;
            t.Department = owner.Department;
            t.Subject = s[0].Replace("{lob}", lob).Replace("{share}", sharePath);
            t.Category = s[1];
            t.Urgency = s[2];
            t.Status = s[3];
            t.Description = s[5].Replace("{lob}", lob).Replace("{share}", sharePath);
            t.Created = DateTime.Today.AddDays(-daysAgo).AddHours(8 + ((i * 3) % 9)).AddMinutes((i * 17) % 60);

            XmlElement el = AppendTicket(doc, t);
            if (s[6].Length > 0)
            {
                AppendReply(doc, el, agent, t.Created.AddHours(2).AddMinutes(11 + i), s[6].Replace("{lob}", lob).Replace("{share}", sharePath));
            }
        }

        doc.DocumentElement.SetAttribute("seeded", "true");
        return true;
    }
}
