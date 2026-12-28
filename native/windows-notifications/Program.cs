using System.Runtime.CompilerServices;
using System.Text.Json;
using Microsoft.Windows.ApplicationModel.DynamicDependency;
using Microsoft.Windows.PushNotifications;

internal static class Program
{
    private static int Main(string[] args)
    {
        var serving = args.Length == 2 && args[0] == "--serve"
            && NotificationPayload.Id(args[1]) != null;
        var activation = args.Length == 1 && args[0] == "----AppNotificationActivated:";
        if (!serving && !activation && (args.Length != 1 || args[0] != "--probe")) return 2;
        var initialized = false;
        try
        {
            Bootstrap.Initialize(0x00010008);
            initialized = true;
            if (serving) { Serve(Guid.Parse(args[1])); return 0; }
            if (activation) { Activate(); return 0; }
            Console.WriteLine(JsonSerializer.Serialize(new
            {
                windows_app_sdk_initialized = true,
                push_api_supported = ProbeSupported(),
                activator_registered = false,
                channel_requested = false,
                push_delivery_verified = false
            }));
            return 0;
        }
        catch (Exception exception)
        {
            Console.WriteLine(JsonSerializer.Serialize(new
            {
                windows_app_sdk_initialized = initialized,
                push_api_supported = false,
                error_hresult = exception.HResult.ToString("X8"),
                activator_registered = false,
                channel_requested = false,
                push_delivery_verified = false
            }));
            return 1;
        }
        finally
        {
            if (initialized) Bootstrap.Shutdown();
        }
    }

    // Resolve the WinRT class only after establishing the framework dependency.
    [MethodImpl(MethodImplOptions.NoInlining)]
    private static bool ProbeSupported() => PushNotificationManager.IsSupported();

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void Serve(Guid remoteId)
    {
        using var host = new NotificationHost(remoteId);
        host.Run().GetAwaiter().GetResult();
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void Activate() => ColdActivation.Run();
}
