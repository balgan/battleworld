using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Web.Hosting;
using System.Xml;

public class DocumentInfo
{
    public string FileName { get; set; }
    public string Category { get; set; }
    public string UploadedBy { get; set; }
    public long Size { get; set; }
    public DateTime Modified { get; set; }

    public DocumentInfo()
    {
        FileName = "";
        Category = "General";
        UploadedBy = "";
    }

    public string SizeText
    {
        get
        {
            if (Size >= 1048576)
            {
                return (Size / 1048576.0).ToString("0.0", CultureInfo.InvariantCulture) + " MB";
            }
            if (Size >= 1024)
            {
                return (Size / 1024.0).ToString("0", CultureInfo.InvariantCulture) + " KB";
            }
            return Size.ToString(CultureInfo.InvariantCulture) + " bytes";
        }
    }

    public string Extension
    {
        get
        {
            string ext = Path.GetExtension(FileName);
            if (string.IsNullOrEmpty(ext))
            {
                return "file";
            }
            return ext.TrimStart('.').ToLowerInvariant();
        }
    }
}

/// <summary>
/// The shared documents library. Files live in the upload folder; category and uploader
/// are remembered in App_Data\documents.xml.
/// </summary>
public static class DocumentIndex
{
    private static readonly object Sync = new object();

    public static readonly string[] Categories = new string[]
    {
        "General", "HR & Benefits", "Finance", "IT", "Policies", "Forms & Templates"
    };

    public static string UploadFolder
    {
        get { return SiteData.Setting("UploadFolder", "~/Uploads/"); }
    }

    public static string UploadRoot
    {
        get { return HostingEnvironment.MapPath(UploadFolder); }
    }

    private static string FilePath
    {
        get { return SiteData.DataPath("documents.xml"); }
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
            doc.LoadXml("<?xml version=\"1.0\" encoding=\"utf-8\"?><documents />");
        }
        return doc;
    }

    private static XmlElement FindEntry(XmlDocument doc, string fileName)
    {
        XmlNodeList nodes = doc.DocumentElement.SelectNodes("document");
        foreach (XmlNode n in nodes)
        {
            XmlElement el = n as XmlElement;
            if (el != null && string.Equals(el.GetAttribute("file"), fileName, StringComparison.OrdinalIgnoreCase))
            {
                return el;
            }
        }
        return null;
    }

    public static void Record(string fileName, string category, string uploadedBy)
    {
        lock (Sync)
        {
            XmlDocument doc = LoadDoc();
            XmlElement el = FindEntry(doc, fileName);
            if (el == null)
            {
                el = doc.CreateElement("document");
                doc.DocumentElement.AppendChild(el);
            }
            el.SetAttribute("file", StoreUtil.Tidy(fileName));
            el.SetAttribute("category", StoreUtil.Tidy(category));
            el.SetAttribute("uploadedBy", StoreUtil.Tidy(uploadedBy));
            el.SetAttribute("uploaded", DateTime.Now.ToString("s", CultureInfo.InvariantCulture));
            StoreUtil.Save(doc, FilePath);
        }
    }

    private static int ByName(DocumentInfo a, DocumentInfo b)
    {
        return string.Compare(a.FileName, b.FileName, StringComparison.OrdinalIgnoreCase);
    }

    public static List<DocumentInfo> Files()
    {
        List<DocumentInfo> list = new List<DocumentInfo>();
        string root = UploadRoot;
        if (!Directory.Exists(root))
        {
            return list;
        }

        XmlDocument doc = null;
        lock (Sync)
        {
            try
            {
                doc = LoadDoc();
            }
            catch (Exception ex)
            {
                AppLog.Write("documents", "Could not read documents.xml: " + ex.Message);
            }
        }

        string[] files = Directory.GetFiles(root);
        for (int i = 0; i < files.Length; i++)
        {
            FileInfo fi = new FileInfo(files[i]);
            DocumentInfo d = new DocumentInfo();
            d.FileName = fi.Name;
            d.Size = fi.Length;
            d.Modified = fi.LastWriteTime;
            if (doc != null)
            {
                XmlElement el = FindEntry(doc, fi.Name);
                if (el != null)
                {
                    if (el.GetAttribute("category").Length > 0)
                    {
                        d.Category = el.GetAttribute("category");
                    }
                    d.UploadedBy = el.GetAttribute("uploadedBy");
                }
            }
            list.Add(d);
        }
        list.Sort(ByName);
        return list;
    }
}
