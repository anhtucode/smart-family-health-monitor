// Verify the real application's Dart WSS reader with this test's synthetic device.
import 'dart:io';
import 'dart:convert';
import '../client/lib/api.dart';

Future<void> main(List<String> args) async {
  if (args.isEmpty || args.length > 2 || (args.length == 2 && args[1] != '--check-fixture')) {
    throw StateError('Provide a private fixture JSON path, optionally --check-fixture');
  }
  final file = File(await File(args.first).resolveSymbolicLinks());
  final privateRoot = await Directory('.runtime/local-stack').resolveSymbolicLinks();
  final parent = await file.parent.resolveSymbolicLinks();
  if (parent.toLowerCase() != privateRoot.toLowerCase()) {
    throw StateError('Fixture must stay inside the private stack directory');
  }
  final fixture = jsonDecode(await file.readAsString()) as Map<String, dynamic>;
  if (fixture['token'] is! String || fixture['profile_id'] is! String) {
    throw StateError('Invalid private fixture structure');
  }
  if (args.length == 2) {
    stdout.writeln('Private fixture path and structure accepted; no network request sent');
    return;
  }
  final api = NativeHealthApi(Uri.parse('https://localhost:8443'),
      trustedCa: await File('output/local-ca.pem').readAsBytes());
  api.token = fixture['token'] as String;
  try {
    final frame = await api.monitor(fixture['profile_id'] as String).firstWhere((data) =>
        data['data_state'] == 'CURRENT' && data['live_measurement'] != null)
        .timeout(const Duration(seconds: 20));
    final measurement = object(frame['live_measurement']);
    if (measurement['heart_rate'] is! num || measurement['spo2'] is! num ||
        measurement['quality'] != 'VALID' || measurement['contact_detected'] != true) {
      throw StateError('Expected the synthetic valid measurement over actual WSS');
    }
    stdout.writeln('PASS Actual NativeHealthApi receives current synthetic MQTT data over WSS');
  } finally {
    api.dispose();
  }
}
