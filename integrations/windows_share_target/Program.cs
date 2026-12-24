using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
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
    private static readonly string DefaultServerUrl =
        Environment.GetEnvironmentVariable("WELITHUB_URL") ?? "http://127.0.0.1:8765";

    private static string ResolveInboxDir()
    {
        var env = Environment.GetEnvironmentVariable("WELITHUB_INBOX_DIR");
        if (!string.IsNullOrWhiteSpace(env)) return env;
        // Walk up from app/ to repo root data/inbox
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null)
        {
            if (File.Exists(Path.Combine(dir.FullName, "pyproject.toml")))
            {
                return Path.Combine(dir.FullName, "data", "inbox");
            }
            dir = dir.Parent;
        }
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "WeLitHubInbox");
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

        var inbox = ResolveInboxDir();
        var msg = $"WeLitHub 文献中转接收器已就绪！\n\nWebUI 地址：{DefaultServerUrl}\n本地兜底收件箱：{inbox}\n\n在微信中选择消息 -> 转发 -> 转发到其他应用 -> 选择「WeLitHub 文献中转站」即可直接投递到 WebUI。";
        if (MessageBox.Show(msg + "\n\n是否打开 WebUI？", "WeLitHub 文献中转站", MessageBoxButtons.YesNo, MessageBoxIcon.Information) == DialogResult.Yes)
        {
            Process.Start(new ProcessStartInfo(DefaultServerUrl) { UseShellExecute = true });
        }
    }

    private static async Task<bool> TryPushToWebUiAsync(string filePath, string fileName)
    {
        try
        {
            using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(8) };
            using var form = new MultipartFormDataContent();
            byte[] bytes = await File.ReadAllBytesAsync(filePath);
            var content = new ByteArrayContent(bytes);
            content.Headers.ContentType = new MediaTypeHeaderValue("application/octet-stream");
            form.Add(content, "file", fileName);
            var resp = await client.PostAsync($"{DefaultServerUrl.TrimEnd('/')}/api/relay/upload", form);
            return resp.IsSuccessStatusCode;
        }
        catch
        {
            return false;
        }
    }

    private static async Task HandleShareAsync(ShareOperation op)
    {
        string inbox = ResolveInboxDir();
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
                        if (await TryPushToWebUiAsync(destPath, file.Name))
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
                if (await TryPushToWebUiAsync(txtPath, txtName))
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
                ? $"已直接投递到 WeLitHub WebUI 中转站：\n- {string.Join("\n- ", uploadedToWebUi)}\n\n前往浏览器中转站即可选择 AI 工具并保存。"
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
