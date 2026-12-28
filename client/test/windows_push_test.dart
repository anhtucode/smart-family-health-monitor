import 'dart:async';

import 'package:family_health/windows_push.dart';
import 'package:flutter_test/flutter_test.dart';

const remoteId = '11111111-1111-4111-8111-111111111111';
const notification = '22222222-2222-4222-8222-222222222222';
const channel = 'https://wns2-test.notify.windows.com/?token=synthetic';

class Bridge extends WindowsPushTransport {
  final controller = StreamController<Map<String, dynamic>>.broadcast();
  final calls = <String>[];
  bool allowed = true, supported = true;
  Object? token = channel;
  Completer<Object?>? gate;
  @override
  Stream<Map<String, dynamic>> get events => controller.stream;
  @override
  Future<Object?> request(String op) async {
    calls.add(op);
    return switch (op) {
      'probe' => {'supported': supported},
      'authorize' => gate == null ? allowed : await gate!.future,
      'token' => token,
      'suspend' => true,
      _ => throw StateError('Unknown operation'),
    };
  }

  @override
  Future<void> dispose() => controller.close();
}

WindowsPushDevice create(Bridge bridge) => WindowsPushDevice(
  transport: bridge,
  enabledForBuild: true,
  remoteId: remoteId,
  windows: true,
);

void main() {
  test('Unconfigured build does not start the helper', () async {
    final bridge = Bridge();
    final device = WindowsPushDevice(transport: bridge, windows: true);
    await device.initialize();
    expect(device.unavailableReason, isNotNull);
    expect(bridge.calls, isEmpty);
    await device.dispose();
  });
  test('Invalid or zero remote ID never starts helper', () async {
    for (final id in [
      '',
      'not-an-id',
      '00000000-0000-0000-0000-000000000000',
    ]) {
      final bridge = Bridge();
      final device = WindowsPushDevice(
        transport: bridge,
        enabledForBuild: true,
        remoteId: id,
        windows: true,
      );
      await device.initialize();
      expect(bridge.calls, isEmpty);
      await device.dispose();
    }
  });
  test('Probe has no consent or token side effects', () async {
    final bridge = Bridge();
    final device = create(bridge);
    await device.initialize();
    expect(bridge.calls, ['probe']);
    expect(device.consented, isFalse);
    expect(await device.currentToken(), isNull);
    await device.dispose();
  });
  test('Unsupported API disables registration', () async {
    final bridge = Bridge()..supported = false;
    final device = create(bridge);
    await device.initialize();
    expect(device.unavailableReason, isNotNull);
    expect(await device.authorize(), isFalse);
    expect(bridge.calls, ['probe']);
    await device.dispose();
  });
  test('Consent registers a WINDOWS channel and suspend clears it', () async {
    final bridge = Bridge();
    final device = create(bridge);
    await device.initialize();
    expect(await device.authorize(), isTrue);
    expect(device.platform, 'WINDOWS');
    expect(await device.currentToken(), channel);
    await device.suspend();
    expect(device.consented, isFalse);
    expect(await device.currentToken(), isNull);
    expect(bridge.calls, ['probe', 'authorize', 'token', 'suspend']);
    await device.dispose();
  });
  test('Denied consent does not ask for a token', () async {
    final bridge = Bridge()..allowed = false;
    final device = create(bridge);
    await device.initialize();
    expect(await device.authorize(), isFalse);
    expect(await device.currentToken(), isNull);
    expect(bridge.calls, ['probe', 'authorize']);
    await device.dispose();
  });
  test('Channel is constrained to WNS HTTPS endpoint', () async {
    final bridge = Bridge();
    final device = create(bridge);
    await device.initialize();
    await device.authorize();
    for (final bad in [
      'http://wns2-test.notify.windows.com/',
      'https://example.test/',
      'https://notify.windows.com.evil.test/',
      'https://a.notify.windows.com:444/',
      'https://user@a.notify.windows.com/',
      'https://a.notify.windows.com/#fragment',
      'https://a.notify.windows.com/\n',
      123,
      null,
    ]) {
      bridge.token = bad;
      expect(await device.currentToken(), isNull);
    }
    await device.dispose();
  });
  test('Only consented UUID signals reach coordinator', () async {
    final bridge = Bridge();
    final device = create(bridge);
    final seen = <String>[];
    final sub = device.signals.listen(
      (signal) => seen.add('${signal.notificationId}/${signal.opened}'),
    );
    await device.initialize();
    bridge.controller.add({'notification_id': notification, 'opened': true});
    await Future<void>.delayed(Duration.zero);
    expect(seen, isEmpty);
    await device.authorize();
    bridge.controller.add({
      'notification_id': 'https://example.test/',
      'opened': true,
    });
    bridge.controller.add({'notification_id': notification, 'opened': true});
    await Future<void>.delayed(Duration.zero);
    expect(seen, ['$notification/true']);
    await device.suspend();
    bridge.controller.add({'notification_id': notification});
    await Future<void>.delayed(Duration.zero);
    expect(seen, hasLength(1));
    await sub.cancel();
    await device.dispose();
  });
  test('Consent response after suspend cannot reenable device', () async {
    final bridge = Bridge()..gate = Completer<Object?>();
    final device = create(bridge);
    await device.initialize();
    final pending = device.authorize();
    await device.suspend();
    bridge.gate!.complete(true);
    expect(await pending, isFalse);
    expect(device.consented, isFalse);
    await device.dispose();
  });
  test(
    'Consent response after disposal does not start renewal timer',
    () async {
      final bridge = Bridge()..gate = Completer<Object?>();
      final device = create(bridge);
      await device.initialize();
      final pending = device.authorize();
      await device.dispose();
      bridge.gate!.complete(true);
      expect(await pending, isFalse);
      expect(device.consented, isFalse);
    },
  );
}
