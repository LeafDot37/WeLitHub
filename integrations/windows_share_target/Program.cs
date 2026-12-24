using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;
using System.Windows.Forms;
using Windows.ApplicationModel;
using Windows.ApplicationModel.Activation;
using Windows.ApplicationModel.DataTransfer;
using Windows.ApplicationModel.DataTransfer.ShareTarget;
using Windows.Storage;

namespace WeLitHubShareTarget;

internal static class Program
{
    private static string? FindRepoRoot()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null)
        {
            if (File.Exists(Path.Combine(dir.FullName, "pyproject.toml")))
            {
                return dir.FullName;
            }
            dir = dir.Parent;
        }
        return null;
    }

    private static (string ServerUrl, string InboxDir) ResolveRuntimeTargets()
    {
        string serverUrl = Environment.GetEnvironmentVariable("WELITHUB_URL") ?? "http://127.0.0.1:8765";
        string? envInbox = Environment.GetEnvironmentVariable("WELITHUB_INBOX_DIR");
        string? repoRoot = FindRepoRoot();

        string? cfgDataDir = null;
        if (repoRoot != null)
        {
            string cfgPath = Path.Combine(repoRoot, "config.json");
            if (File.Exists(cfgPath))
            {
                try
                {
                    using var doc = JsonDocument.Parse(File.ReadAllText(cfgPath, Encoding.UTF8));
                    var root = doc.RootElement;
                    if (string.IsNullOrWhiteSpace(Environment.GetEnvironmentVariable("WELITHUB_URL")))
                    {
                        string host = root.TryGetProperty("host", out var h) && h.ValueKind == JsonValueKind.String ? (h.GetString() ?? "127.0.0.1") : "127.0.0.1";
                        int port = root.TryGetProperty("port", out var p) && p.TryGetInt32(out var pv) ? pv : 8765;
                        serverUrl = $"http://{host}:{port}";
                    }
                    if (root.TryGetProperty("data_dir", out var dd) && dd.ValueKind == JsonValueKind.String)
                    {
                        cfgDataDir = dd.GetString();
                    }
                }
                catch
                {
                    // Ignore malformed config.json and fall back to defaults
                }
            }
        }

        string inboxDir;
        if (!string.IsNullOrWhiteSpace(envInbox))
        {
            inboxDir = envInbox;
        }
        else if (!string.IsNullOrWhiteSpace(cfgDataDir) && repoRoot != null)
        {
            string baseData = Path.IsPathRooted(cfgDataDir)
                ? cfgDataDir
                : Path.GetFullPath(Path.Combine(repoRoot, cfgDataDir));
            inboxDir = Path.Combine(baseData, "inbox");
        }
        else if (repoRoot != null)
        {
            inboxDir = Path.Combine(repoRoot, "data", "inbox");
        }
        else
        {
            inboxDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "WeLitHubInbox");
        }

        return (serverUrl, inboxDir);
    }

    [STAThread]
    private static void Main()
    {
        ApplicationConfiguration.Initialize();

        IActivatedEventArgs? activatedArgs = null;
        try
        {
            activatedArgs = AppInstance.GetActivatedEventArgs();
        }
        catch
        {
            // Running outside MSIX package identity
        }

        if (activatedArgs?.Kind == ActivationKind.ShareTarget &&
            activatedArgs is ShareTargetActivatedEventArgs shareArgs)
        {
            HandleShareAsync(shareArgs.ShareOperation).GetAwaiter().GetResult();
            return;
        }

        var (serverUrl, inbox) = ResolveRuntimeTargets();
        var msg = $"WeLitHub 文献中转接收器已就绪！\n\nWebUI 地址：{serverUrl}\n本地兜底收件箱：{inbox}\n\n在微信中选择消息 -> 转发 -> 转发到其他应用 -> 选择「WeLitHub 文献中转站」即可直接投递到 WebUI。";
        if (MessageBox.Show(msg + "\n\n是否打开 WebUI？", "WeLitHub 文献中转站", MessageBoxButtons.YesNo, MessageBoxIcon.Information) == DialogResult.Yes)
        {
            Process.Start(new ProcessStartInfo(serverUrl) { UseShellExecute = true });
        }
    }

    private static async Task<bool> TryPushToWebUiAsync(string serverUrl, string filePath, string fileName)
    {
        try
        {
            using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(25) };
            using var form = new MultipartFormDataContent();
            byte[] bytes = await File.ReadAllBytesAsync(filePath);
            var content = new ByteArrayContent(bytes);
            content.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
            string ext = Path.GetExtension(fileName);
            content.Headers.ContentDisposition = new ContentDispositionHeaderValue("form-data")
            {
                Name = "\"file\"",
                FileName = $"\"upload{ext}\"",
                FileNameStar = fileName,
            };
            form.Add(content);
            var resp = await client.PostAsync($"{serverUrl.TrimEnd('/')}/api/relay/upload", form);
            return resp.IsSuccessStatusCode;
        }
        catch
        {
            return false;
        }
    }

    private static async Task HandleShareAsync(ShareOperation op)
    {
        var (serverUrl, inbox) = ResolveRuntimeTargets();
        Directory.CreateDirectory(inbox);
        string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss_fff");
        var uploadedToWebUi = new List<string>();
        var savedLocally = new List<string>();

        try
        {
            op.ReportStarted();
            DataPackageView data = op.Data;
            var textBuf = new StringBuilder();

            if (!string.IsNullOrWhiteSpace(data.Properties.Title))
                textBuf.AppendLine($"标题: {data.Properties.Title}");
            if (data.Contains(StandardDataFormats.WebLink))
                textBuf.AppendLine((await data.GetWebLinkAsync()).ToString());
            if (data.Contains(StandardDataFormats.Uri))
                textBuf.AppendLine((await data.GetUriAsync()).ToString());
            if (data.Contains(StandardDataFormats.Text))
                textBuf.AppendLine(await data.GetTextAsync());

            if (data.Contains(StandardDataFormats.StorageItems))
            {
                foreach (IStorageItem item in await data.GetStorageItemsAsync())
                {
                    if (item is StorageFile file)
                    {
                        string localName = $"{stamp}_{file.Name}";
                        string destPath = Path.Combine(inbox, localName);
                        using (var src = await file.OpenStreamForReadAsync())
                        using (var dst = File.Create(destPath))
                        {
                            await src.CopyToAsync(dst);
                        }
                        if (await TryPushToWebUiAsync(serverUrl, destPath, file.Name))
                        {
                            uploadedToWebUi.Add(file.Name);
                            File.Delete(destPath);
                        }
                        else
                        {
                            savedLocally.Add(destPath);
                        }
                    }
                }
            }

            if (textBuf.Length > 0 && uploadedToWebUi.Count == 0 && savedLocally.Count == 0)
            {
                string txtName = $"share_{stamp}.txt";
                string txtPath = Path.Combine(inbox, txtName);
                await File.WriteAllTextAsync(txtPath, textBuf.ToString(), new UTF8Encoding(false));
                if (await TryPushToWebUiAsync(serverUrl, txtPath, txtName))
                {
                    uploadedToWebUi.Add(txtName);
                    File.Delete(txtPath);
                }
                else
                {
                    savedLocally.Add(txtPath);
                }
            }

            op.ReportCompleted();

            string statusMsg = uploadedToWebUi.Count > 0
                ? $"已直接投递到 WeLitHub WebUI 中转站：\n- {string.Join("\n- ", uploadedToWebUi)}\n\nWebUI 中转队列将在几秒内自动刷新。"
                : $"WeLitHub WebUI 未启动，已暂存到本地收件箱：\n- {string.Join("\n- ", savedLocally)}\n\n下次启动 WebUI 时会自动导入中转站。";
            MessageBox.Show(statusMsg, "WeLitHub 文献中转站", MessageBoxButtons.OK, MessageBoxIcon.Information);
        }
        catch (Exception ex)
        {
            op.ReportError(ex.Message);
            MessageBox.Show($"接收失败：{ex.Message}", "WeLitHub 文献中转站", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
