using System.Text.Json;

const string id = "12345678-ABCD-4321-ABCD-123456789ABC";
var count = 0;
void Equal(string? actual, string? expected)
{
    if (actual != expected) throw new InvalidOperationException("Payload check failed");
    count++;
}
Equal(NotificationPayload.FromArguments("notification_id=" + id), id.ToLowerInvariant());
Equal(NotificationPayload.FromArguments("notification_id=" + id + "&alert_id=" + id), id.ToLowerInvariant());
foreach (var value in new string?[] {
    null, "", "notification_id=https://example.test", "notification_id=../../x",
    "notification_id=00000000-0000-0000-0000-000000000000", "notification_id=" + id + "&notification_id=" + id,
    "notification_id=bad&notification_id=" + id, "Notification_id=" + id,
    "notification_id={" + id + "}", "notification_id=" + id + "\n",
    "notification_id=" + id + new string('x', 4096),
}) Equal(NotificationPayload.FromArguments(value), null);
Equal(NotificationPayload.FromJson(JsonSerializer.Serialize(new { notification_id = id })), id.ToLowerInvariant());
foreach (var value in new[] {
    "[]", "null", "true", "broken", "{}", "{\"notification_id\":2}",
    "{\"notification_id\":null}", "{\"notification_id\":\"00000000-0000-0000-0000-000000000000\"}",
    "{\"notification_id\":\"" + id + "\",\"notification_id\":\"" + id + "\"}",
    new string('x', 4097),
}) Equal(NotificationPayload.FromJson(value), null);
Console.WriteLine(JsonSerializer.Serialize(new { passed = count, provider_registered = false }));
