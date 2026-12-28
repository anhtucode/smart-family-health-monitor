using System.Diagnostics;
using Microsoft.Windows.AppLifecycle;
using Microsoft.Windows.AppNotifications;

internal static class ColdActivation
{
    internal static void Run()
    {
        var opened = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
        void Receive(AppNotificationManager sender, AppNotificationActivatedEventArgs args)
        {
            var id = NotificationPayload.FromArguments(args.Argument);
            if (id != null) opened.TrySetResult(id);
        }
        var manager = AppNotificationManager.Default;
        manager.NotificationInvoked += Receive;
        try
        {
            manager.Register();
            try
            {
                var args = AppInstance.GetCurrent().GetActivatedEventArgs();
                if (args.Kind == ExtendedActivationKind.AppNotification)
                    Receive(manager, (AppNotificationActivatedEventArgs)args.Data);
                var id = opened.Task.WaitAsync(TimeSpan.FromSeconds(10)).GetAwaiter().GetResult();
                // Only the UUID reaches the app. It must authenticate and read
                // the notification again using the current Backend permissions.
                var app = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "family_health.exe"));
                if (File.Exists(app))
                {
                    var start = new ProcessStartInfo(app) { UseShellExecute = false };
                    start.ArgumentList.Add("--notification-id=" + id);
                    Process.Start(start);
                }
            }
            finally { manager.Unregister(); }
        }
        finally { manager.NotificationInvoked -= Receive; }
    }
}
