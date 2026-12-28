using System;
using System.IO;
using System.Text;
using System.Web;
using System.Web.Hosting;

/// <summary>
/// Application activity log. One tab-separated file per day under App_Data\logs.
/// Columns: timestamp, client address, user, category, message.
/// </summary>
public static class AppLog
{
    private static readonly object Sync = new object();

    public static void Write(string category, string message)
    {
        try
        {
            string dir = Path.Combine(HostingEnvironment.MapPath("~/App_Data"), "logs");
            if (!Directory.Exists(dir))
            {
                Directory.CreateDirectory(dir);
            }
            string file = Path.Combine(dir, "intranet-" + DateTime.Now.ToString("yyyyMMdd") + ".log");

            string user = "-";
            string ip = "-";
            HttpContext ctx = HttpContext.Current;
            if (ctx != null)
            {
                try
                {
                    if (ctx.User != null && ctx.User.Identity != null && ctx.User.Identity.IsAuthenticated)
                    {
                        user = ctx.User.Identity.Name;
                    }
                    ip = ctx.Request.UserHostAddress;
                    string forwarded = ctx.Request.Headers["X-Forwarded-For"];
                    if (!string.IsNullOrEmpty(forwarded))
                    {
                        ip = ip + " (" + Clean(forwarded) + ")";
                    }
                }
                catch (Exception)
                {
                }
            }

            string line = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "\t" + ip + "\t" + user + "\t" + Clean(category) + "\t" + Clean(message);
            lock (Sync)
            {
                File.AppendAllText(file, line + Environment.NewLine, Encoding.UTF8);
            }
        }
        catch (Exception)
        {
        }
    }

    private static string Clean(string s)
    {
        if (s == null)
        {
            return "";
        }
        return s.Replace("\r", " ").Replace("\n", " ").Replace("\t", " ");
    }
}
