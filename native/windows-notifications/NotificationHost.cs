using System.Text;
using System.Text.Json;
using Microsoft.Windows.AppNotifications;
using Microsoft.Windows.PushNotifications;

internal sealed class NotificationHost : IDisposable
{
    private readonly Guid remoteId;
    private readonly object outputLock = new();
    private PushNotificationChannel? channel;
    private bool registered;
    private volatile bool consented;

    internal NotificationHost(Guid remoteId)
    {
        this.remoteId = remoteId;
        // Both handlers must exist before registering their respective activators.
        AppNotificationManager.Default.NotificationInvoked += OnOpened;
        PushNotificationManager.Default.PushReceived += OnReceived;
    }

    private void Write(object value)
    {
        lock (outputLock) { Console.WriteLine(JsonSerializer.Serialize(value)); Console.Out.Flush(); }
    }

    private void Signal(string? id, bool opened)
    {
        if (id != null && consented)
            Write(new { @event = "signal", notification_id = id, opened });
    }

    private void OnOpened(AppNotificationManager sender, AppNotificationActivatedEventArgs args) =>
        Signal(NotificationPayload.FromArguments(args.Argument), true);

    private void OnReceived(PushNotificationManager sender, PushNotificationReceivedEventArgs args) =>
        Signal(NotificationPayload.FromJson(Encoding.UTF8.GetString(args.Payload)), false);

    private bool Authorize()
    {
        if (!PushNotificationManager.IsSupported()) return false;
        if (!registered)
        {
            AppNotificationManager.Default.Register();
            try { PushNotificationManager.Default.Register(); }
            catch
            {
                try { PushNotificationManager.Default.UnregisterAll(); }
                finally { AppNotificationManager.Default.UnregisterAll(); }
                throw;
            }
            registered = true;
        }
        consented = AppNotificationManager.Default.Setting == AppNotificationSetting.Enabled;
        if (!consented)
        {
            try { PushNotificationManager.Default.UnregisterAll(); }
            finally { AppNotificationManager.Default.UnregisterAll(); registered = false; }
        }
        return consented;
    }

    private async Task<string?> Token()
    {
        if (!consented || !registered) return null;
        if (AppNotificationManager.Default.Setting != AppNotificationSetting.Enabled)
        {
            await Suspend();
            return null;
        }
        if (channel != null && channel.ExpirationTime > DateTimeOffset.UtcNow.AddMinutes(5))
            return channel.Uri.ToString();
        var operation = PushNotificationManager.Default.CreateChannelAsync(remoteId);
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(35));
        var result = await operation.AsTask(timeout.Token);
        if (result.Status != PushNotificationChannelStatus.CompletedSuccess) return null;
        var fresh = result.Channel;
        var uri = fresh.Uri;
        if (uri.Scheme != "https" || !uri.Host.EndsWith(".notify.windows.com", StringComparison.OrdinalIgnoreCase)
            || uri.Port != 443 || uri.UserInfo.Length != 0 || uri.Fragment.Length != 0
            || uri.ToString().Length > 4096 || fresh.ExpirationTime <= DateTimeOffset.UtcNow)
        {
            fresh.Close();
            return null;
        }
        var previous = channel;
        channel = fresh;
        if (previous != null && previous.Uri != channel.Uri) previous.Close();
        return channel.Uri.ToString();
    }

    private async Task Suspend()
    {
        consented = false;
        var old = channel;
        channel = null;
        try { old?.Close(); }
        finally
        {
            if (registered)
            {
                try { await AppNotificationManager.Default.RemoveAllAsync(); }
                finally
                {
                    try { PushNotificationManager.Default.UnregisterAll(); }
                    finally { AppNotificationManager.Default.UnregisterAll(); registered = false; }
                }
            }
        }
    }

    internal async Task Run()
    {
        while (await Console.In.ReadLineAsync() is { } line)
        {
            if (line.Length > 8192) return;
            long id;
            string? operation;
            try
            {
                using var json = JsonDocument.Parse(line, new JsonDocumentOptions { MaxDepth = 4 });
                id = json.RootElement.GetProperty("id").GetInt64();
                operation = json.RootElement.GetProperty("op").GetString();
                if (id < 1) return;
            }
            catch (Exception e) when (e is JsonException or InvalidOperationException
                                      or KeyNotFoundException or FormatException) { return; }
            try
            {
                object? result = operation switch
                {
                    "probe" => new { supported = PushNotificationManager.IsSupported() },
                    "authorize" => Authorize(),
                    "token" => await Token(),
                    "suspend" => await SuspendResult(),
                    _ => throw new InvalidOperationException()
                };
                Write(new { id, result });
            }
            catch
            {
                // Never expose channel URIs, native exception messages or payloads.
                Write(new { id, error = "WINDOWS_PUSH_UNAVAILABLE" });
            }
        }
    }

    private async Task<bool> SuspendResult() { await Suspend(); return true; }

    public void Dispose()
    {
        consented = false;
        AppNotificationManager.Default.NotificationInvoked -= OnOpened;
        PushNotificationManager.Default.PushReceived -= OnReceived;
        if (registered)
        {
            // Preserve persistent activation metadata on normal application exit.
            // Explicit disable/logout uses Suspend and removes the registration.
            try { PushNotificationManager.Default.Unregister(); }
            finally { AppNotificationManager.Default.Unregister(); }
        }
    }
}
