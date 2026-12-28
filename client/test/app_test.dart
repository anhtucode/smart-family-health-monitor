import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:family_health/api.dart';
import 'package:family_health/main.dart';
import 'package:family_health/session.dart';

class FakeApi extends HealthApi {
  final stream = StreamController<Json>.broadcast();
  final calls = <String>[];
  static const profile = '10000000-0000-0000-0000-000000000001';
  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    calls.add('$method $path');
    if (path == '/api/auth/login')
      return {
        'access_token': 'synthetic',
        'expires_at': DateTime.now()
            .toUtc()
            .add(const Duration(hours: 1))
            .toIso8601String(),
        'user': {
          'user_id': 'test-user',
          'display_name': 'Người thử',
          'email': 'test@example.test',
        },
      };
    if (path == '/api/profiles')
      return [
        {'profile_id': profile, 'full_name': 'Hồ sơ thử'},
      ];
    if (path.endsWith('/permissions'))
      return {
        'is_manager': true,
        'VIEW_HEALTH': true,
        'MANAGE_DEVICE': true,
        'MANAGE_ALERT': true,
        'MANAGE_PROFILE': true,
      };
    if (path.endsWith('/measurements/latest'))
      return {
        'data_state': 'CURRENT',
        'live_measurement': {'heart_rate': 80, 'spo2': 98},
        'latest_measurement': {
          'measured_at': DateTime.now().toUtc().toIso8601String(),
        },
        'monitoring': {
          'assigned': true,
          'serial_number': 'SIM',
          'firmware_version': 'SIMULATOR-SYNTHETIC-TEST',
          'connection_state': 'ONLINE',
          'session': {'state': 'ACTIVE', 'session_id': 'test-session'},
        },
      };
    if (path.endsWith('/statistics'))
      return {'observed_count': 0, 'valid_count': 0, 'excluded_count': 0};
    if (path.endsWith('/measurements') ||
        path.endsWith('/alerts') ||
        path == '/api/notifications')
      return {'items': []};
    return <dynamic>[];
  }

  @override
  Stream<Json> monitor(String profile) => stream.stream;
  @override
  void closeStreams() {}
  @override
  void dispose() {
    unawaited(stream.close());
  }
}

class ClosingApi extends FakeApi {
  int cancelled = 0;
  @override
  Stream<Json> monitor(String profile) => StreamController<Json>(
    onCancel: () async {
      cancelled++;
      throw const ApiError(0, 'STREAM_CLOSED', 'Kết nối realtime đã ngắt.');
    },
  ).stream;
}

void main() {
  testWidgets('Late socket closure allows reconnect and screen disposal', (
    tester,
  ) async {
    final api = ClosingApi();
    final session = AppSession(api);
    await session.signIn('test@example.test', 'test');
    await tester.pumpWidget(FamilyHealthApp(session: session));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Hồ sơ thử'));
    await tester.pumpAndSettle();
    await tester.pump(const Duration(seconds: 5));
    await tester.pump(const Duration(seconds: 1));
    await tester.pump();
    expect(api.cancelled, 1);
    expect(find.text('80.0 bpm'), findsOneWidget);
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pump();
    expect(api.cancelled, 2);
    expect(tester.takeException(), isNull);
    session.dispose();
  });
  testWidgets('A silent stream clears live values before reconnecting', (
    tester,
  ) async {
    final api = FakeApi();
    final session = AppSession(api);
    await session.signIn('test@example.test', 'test');
    await tester.pumpWidget(FamilyHealthApp(session: session));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Hồ sơ thử'));
    await tester.pumpAndSettle();
    expect(find.text('80.0 bpm'), findsOneWidget);
    await tester.pump(const Duration(milliseconds: 5100));
    await tester.pump();
    expect(find.text('80.0 bpm'), findsNothing);
    expect(
      find.text('Realtime chưa được cập nhật. Đang thử lại.'),
      findsOneWidget,
    );
    await tester.pumpWidget(const SizedBox.shrink());
    session.dispose();
  });
  testWidgets('Login submits credentials and opens the real app navigation', (
    tester,
  ) async {
    final api = FakeApi();
    final session = AppSession(api);
    addTearDown(session.dispose);
    await tester.pumpWidget(FamilyHealthApp(session: session));
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Email'),
      'test@example.test',
    );
    await tester.enterText(
      find.widgetWithText(TextFormField, 'Mật khẩu'),
      'Test-Password-42!',
    );
    await tester.tap(find.widgetWithText(FilledButton, 'Đăng nhập'));
    await tester.pumpAndSettle();
    expect(find.text('Hồ sơ thử'), findsOneWidget);
    expect(api.calls, contains('POST /api/auth/login'));
    expect(api.calls, contains('GET /api/profiles'));
  });
  testWidgets(
    'Stale or revoked live access removes the displayed health values',
    (tester) async {
      final api = FakeApi();
      final session = AppSession(api);
      addTearDown(session.dispose);
      await session.signIn('test@example.test', 'test');
      await tester.pumpWidget(FamilyHealthApp(session: session));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Hồ sơ thử'));
      await tester.pumpAndSettle();
      expect(find.text('80.0 bpm'), findsOneWidget);
      api.stream.add({
        'data_state': 'STALE',
        'live_measurement': null,
        'monitoring': {},
      });
      await tester.pumpAndSettle();
      expect(find.text('80.0 bpm'), findsNothing);
      expect(find.text('Dữ liệu đã cũ'), findsOneWidget);
      api.stream.addError(
        const ApiError(403, 'FORBIDDEN', 'Quyền đã thu hồi.'),
      );
      await tester.pumpAndSettle();
      expect(find.text('80.0 bpm'), findsNothing);
      expect(find.text('Quyền đã thu hồi.'), findsOneWidget);
    },
  );
  testWidgets(
    'Session expiry removes protected routes as well as the home screen',
    (tester) async {
      final api = FakeApi();
      final session = AppSession(api);
      addTearDown(session.dispose);
      await session.signIn('test@example.test', 'test');
      await tester.pumpWidget(FamilyHealthApp(session: session));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Hồ sơ thử'));
      await tester.pumpAndSettle();
      api.stream.addError(
        const ApiError(401, 'UNAUTHORIZED', 'Phiên hết hạn.'),
      );
      await tester.pumpAndSettle();
      expect(find.text('Hồ sơ thử'), findsNothing);
      expect(find.widgetWithText(FilledButton, 'Đăng nhập'), findsOneWidget);
      expect(api.token, isNull);
    },
  );
}
