using System.Text.Json;

internal static class NotificationPayload
{
    internal static string? Id(string? value) =>
        value?.Length == 36 && Guid.TryParseExact(value, "D", out var id) && id != Guid.Empty ? id.ToString("D") : null;

    internal static string? FromArguments(string? arguments)
    {
        if (arguments == null || arguments.Length > 4096) return null;
        string? result = null;
        foreach (var part in arguments.Split('&'))
        {
            var pair = part.Split('=', 2);
            if (pair.Length != 2 || pair[0] != "notification_id") continue;
            if (result != null) return null;
            result = Id(pair[1]);
            if (result == null) return null;
        }
        return result;
    }

    internal static string? FromJson(string payload)
    {
        if (payload.Length > 4096) return null;
        try
        {
            using var json = JsonDocument.Parse(payload, new JsonDocumentOptions { MaxDepth = 8 });
            var fields = json.RootElement.EnumerateObject().Where(p => p.Name == "notification_id").ToArray();
            return fields.Length == 1 && fields[0].Value.ValueKind == JsonValueKind.String
                ? Id(fields[0].Value.GetString()) : null;
        }
        catch (Exception e) when (e is JsonException or InvalidOperationException) { return null; }
    }
}
