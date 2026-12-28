<%@ WebHandler Language="C#" Class="Download" %>

using System;
using System.IO;
using System.Web;

/// <summary>
/// Sends a document from the shared library to the browser as a download.
/// </summary>
public class Download : IHttpHandler
{
    public void ProcessRequest(HttpContext context)
    {
        string file = context.Request.QueryString["file"];
        if (string.IsNullOrEmpty(file))
        {
            context.Response.StatusCode = 400;
            context.Response.TrySkipIisCustomErrors = true;
            context.Response.ContentType = "text/plain";
            context.Response.Write("No file was requested.");
            return;
        }

        string root = context.Server.MapPath(DocumentIndex.UploadFolder);
        string path = Path.Combine(root, file);

        if (!File.Exists(path))
        {
            context.Response.StatusCode = 404;
            context.Response.TrySkipIisCustomErrors = true;
            context.Response.ContentType = "text/plain";
            context.Response.Write("The document " + path + " could not be found. It may have been renamed or removed.");
            return;
        }

        FileInfo info = new FileInfo(path);
        AppLog.Write("documents", "Download: " + file + " (" + info.Length + " bytes)");

        context.Response.Clear();
        context.Response.ContentType = "application/octet-stream";
        context.Response.AddHeader("Content-Disposition", "attachment; filename=\"" + info.Name + "\"");
        context.Response.TransmitFile(path);
    }

    public bool IsReusable
    {
        get { return true; }
    }
}
