using System;
using System.Web;

/// <summary>
/// Small formatting helpers shared by the pages.
/// </summary>
public static class PageUtil
{
    public static string Initials(string name)
    {
        if (string.IsNullOrEmpty(name))
        {
            return "?";
        }
        string[] words = name.Trim().Split(new char[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
        if (words.Length == 0)
        {
            return "?";
        }
        string first = words[0].Substring(0, 1);
        string last = "";
        if (words.Length > 1)
        {
            last = words[words.Length - 1].Substring(0, 1);
        }
        return (first + last).ToUpperInvariant();
    }

    public static string StatusCss(string status)
    {
        if (status == null)
        {
            return "tag";
        }
        switch (status.ToLowerInvariant())
        {
            case "open":
                return "tag tag-open";
            case "in progress":
                return "tag tag-progress";
            case "waiting on user":
                return "tag tag-waiting";
            case "resolved":
                return "tag tag-resolved";
            case "closed":
                return "tag tag-closed";
            default:
                return "tag";
        }
    }

    public static string UrgencyCss(string urgency)
    {
        if (string.Equals(urgency, "High", StringComparison.OrdinalIgnoreCase)
            || string.Equals(urgency, "Critical", StringComparison.OrdinalIgnoreCase))
        {
            return "tag tag-high";
        }
        return "tag";
    }

    public static string When(DateTime value)
    {
        if (value == DateTime.MinValue)
        {
            return "";
        }
        return value.ToString("MMM d, yyyy h:mm tt");
    }

    public static string Day(DateTime value)
    {
        if (value == DateTime.MinValue)
        {
            return "";
        }
        return value.ToString("MMM d, yyyy");
    }

    // Encodes text for display and keeps the line breaks the author typed.
    public static string TextToHtml(string text)
    {
        if (string.IsNullOrEmpty(text))
        {
            return "";
        }
        return HttpUtility.HtmlEncode(text).Replace("\r\n", "\n").Replace("\n", "<br />");
    }

    public static string Query(HttpRequest request, string key)
    {
        string v = request.QueryString[key];
        if (v == null)
        {
            return "";
        }
        return v.Trim();
    }
}
