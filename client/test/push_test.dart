import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:family_health/api.dart';
import 'package:family_health/push.dart';
import 'package:family_health/session.dart';
import 'package:family_health/main.dart';
import 'package:material_ui/material_ui.dart';

const notificationId = '11111111-1111-4111-8111-111111111111';
const endpointA = '22222222-2222-4222-8222-222222222222';
const endpointB = '33333333-3333-4333-8333-333333333333';

class Device extends PushDevice {
  @override
  String platform = 'ANDROID';
  final events = StreamController<void>.broadcast();
  final messages = StreamController<PushSignal>.broadcast();
  @override
  String? unavailableReason;
  @override
  bool consented = false;
  bool allowed = true;
  int permissionCalls = 0, suspendCalls = 0;
  String token = 'a' * 32;
  Completer<void>? initializeGate;
  Completer<bool>? permissionGate;
  Completer<String?>? tokenGate;
  final permissionEntered = Completer<void>(), tokenEntered = Completer<void>();
  @override
  Stream<void> get tokenChanges => events.stream;
  @override
  Stream<PushSignal> get signals => messages.stream;
  @override
  Future<void> initialize() async {
    if (initializeGate != null) {
      await initializeGate!.future;
      consented = true;
    }
  }

  @override
  Future<bool> authorize() async {
    permissionCalls++;
    if (!permissionEntered.isCompleted) permissionEntered.complete();
    return consented = permissionGate == null
        ? allowed
        : await permissionGate!.future;
  }

  @override
  Future<String?> currentToken() async {
    if (!tokenEntered.isCompleted) tokenEntered.complete();
    return tokenGate == null ? token : await tokenGate!.future;
  }

  @override
  Future<void> suspend() async {
    suspendCalls++;
    consented = false;
  }

  @override
  Future<void> dispose() async {
    await events.close();
    await messages.close();
  }
}

class Api extends HealthApi {
  final calls =
      <({String method, String path, String? bearer, Object? body})>[];
  Completer<Json>? registerGate, notificationGate;
  final registerEntered = Completer<void>(),
      notificationEntered = Completer<void>();
  bool denyNotification = false;
  int login = 0, registrations = 0;
  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    calls.add((method: method, path: path, bearer: token, body: body));
    if (path == '/api/auth/login') {
      login++;
      return {
        'access_token': 'bearer-$login',
        'expires_at': DateTime.now()
            .toUtc()
            .add(const Duration(hours: 1))
            .toIso8601String(),
        'user': {'user_id': 'user-$login', 'display_name': 'Synthetic user'},
      };
    }
    if (method == 'POST' && path == '/api/push-endpoints') {
      registrations++;
      if (!registerEntered.isCompleted) registerEntered.complete();
      if (registerGate != null) return await registerGate!.future;
      return {'endpoint_id': registrations == 1 ? endpointA : endpointB};
    }
    if (path == '/api/notifications/$notificationId') {
      if (!notificationEntered.isCompleted) notificationEntered.complete();
      if (denyNotification) throw const ApiError(403, 'FORBIDDEN', 'Denied');
      if (notificationGate != null) return await notificationGate!.future;
      return {'notification_id': notificationId, 'event_type': 'NO_CONTACT'};
    }
    if (path == '/api/notifications') return {'items': []};
    if (path == '/api/profiles' || path == '/api/families') return [];
    return null;
  }

  @override
  Stream<Json> monitor(String profile) => const Stream.empty();
  @override
  void closeStreams() {}
  @override
  void dispose() {}
}

class Harness {
  bool closed = false;
  final api = Api();
  final device = Device();
  late final session = AppSession(api);
  late final push = PushCoordinator(session, device);
  Future<void> start({bool signedIn = true}) async {
    if (signedIn)
      await session.signIn('synthetic@example.test', 'synthetic-password');
    await push.initialize();
  }

  Future<void> flush() async {
    await Future<void>.delayed(Duration.zero);
    await push.settled;
    await Future<void>.delayed(Duration.zero);
  }

  void close() {
    if (closed) return;
    closed = true;
    push.dispose();
    session.dispose();
  }
}

void main() {
  late Harness h;
  setUp(() {
    h = Harness();
  });
  tearDown(() {
    h.close();
  });

  test('Unconfigured device makes no permission or endpoint request', () async {
    h.device.unavailableReason = 'Not configured';
    await h.start();
    await h.push.enable();
    expect(h.device.permissionCalls, 0);
    expect(h.api.registrations, 0);
  });
  test('Denied notification permission cannot register an endpoint', () async {
    h.device.allowed = false;
    await h.start();
    await h.push.enable();
    expect(h.api.registrations, 0);
    expect(h.push.enabled, isFalse);
    expect(h.push.error, isNotNull);
  });
  test(
    'Opt-in registers Android token with the current login and dedupes refresh',
    () async {
      await h.start();
      await h.push.enable();
      expect(h.push.enabled, isTrue);
      final call = h.api.calls.singleWhere(
        (c) => c.path == '/api/push-endpoints',
      );
      expect(call.bearer, 'bearer-1');
      expect(call.body, {'platform': 'ANDROID', 'token': 'a' * 32});
      h.device.events.add(null);
      h.device.events.add(null);
      await h.flush();
      expect(h.api.registrations, 1);
    },
  );
  test('Token rotation disables old endpoint and registers only the latest SDK token', () async {
    await h.start();
    await h.push.enable();
    h.device.token = 'b' * 32;
    h.device.events.add(null);
    h.device.token = 'c' * 32;
    h.device.events.add(null);
    await h.flush();
    final operations = h.api.calls
        .where((c) => c.path.startsWith('/api/push-endpoints'))
        .toList();
    expect(operations.map((c) => '${c.method} ${c.path}'), [
      'POST /api/push-endpoints',
      'DELETE /api/push-endpoints/$endpointA',
      'POST /api/push-endpoints',
    ]);
    expect((operations.last.body as Json)['token'], 'c' * 32);
    expect(h.push.enabled, isTrue);
  });
  test('Re-enabling the same identifier after provider unregistration registers again', () async {
    await h.start();
    await h.push.enable();
    h.device.tokenGate = Completer<String?>()..complete(null);
    h.device.events.add(null);
    await h.flush();
    expect(h.push.enabled, isFalse);
    expect(h.push.error, isNotNull);
    h.device.tokenGate = null;
    await h.push.enable();
    expect(h.push.enabled, isTrue);
    expect(h.api.registrations, 2);
  });
  test(
    'Toggle-off during permission prompt prevents later registration',
    () async {
      h.device.permissionGate = Completer<bool>();
      await h.start();
      final enabling = h.push.enable();
      await h.device.permissionEntered.future;
      final disabling = h.push.disable();
      h.device.permissionGate!.complete(true);
      await enabling;
      await disabling;
      expect(h.api.registrations, 0);
      expect(h.device.suspendCalls, 1);
      expect(h.push.enabled, isFalse);
      expect(h.push.busy, isFalse);
    },
  );
  test('Toggle-off compensates a registration that completes late', () async {
    h.api.registerGate = Completer<Json>();
    await h.start();
    final enabling = h.push.enable();
    await h.api.registerEntered.future;
    final disabling = h.push.disable();
    h.api.registerGate!.complete({'endpoint_id': endpointA});
    await enabling;
    await disabling;
    expect(
      h.api.calls.where(
        (c) =>
            c.method == 'DELETE' && c.path == '/api/push-endpoints/$endpointA',
      ),
      hasLength(1),
    );
    expect(h.push.enabled, isFalse);
    expect(h.device.consented, isFalse);
  });
  test(
    'Logout during token retrieval never registers using a missing login',
    () async {
      h.device.tokenGate = Completer<String?>();
      await h.start();
      final enabling = h.push.enable();
      await h.device.tokenEntered.future;
      await h.session.logout();
      h.device.tokenGate!.complete('a' * 32);
      await enabling;
      await h.flush();
      expect(h.api.registrations, 0);
      expect(h.device.consented, isFalse);
      expect(h.session.authenticated, isFalse);
    },
  );
  test('A late registration from account A cannot alter account B or inherit its opt-in', () async {
    h.api.registerGate = Completer<Json>();
    await h.start();
    final enabling = h.push.enable();
    await h.api.registerEntered.future;
    await h.session.logout();
    await h.session.signIn('b@example.test', 'synthetic');
    h.api.registerGate!.complete({'endpoint_id': endpointA});
    await enabling;
    await h.flush();
    expect(
      h.api.calls
          .where((c) => c.method == 'POST' && c.path == '/api/push-endpoints')
          .map((c) => c.bearer),
      ['bearer-1'],
    );
    expect(h.push.enabled, isFalse);
    expect(h.push.error, isNull);
    expect(h.device.consented, isFalse);
    expect(h.session.user?['user_id'], 'user-2');
  });
  test(
    'Payload identifiers are validated and provider text is never trusted',
    () async {
      await h.start();
      await h.push.enable();
      final before = h.api.calls.length;
      expect(
        PushSignal.parse({'notification_id': 'https://untrusted.example/'}),
        isNull,
      );
      await h.push.receive(
        const PushSignal('../../api/profiles', opened: true),
      );
      expect(h.api.calls.length, before);
      final signal = PushSignal.parse({
        'notification_id': notificationId,
        'title': 'Untrusted title',
        'profile_id': 'arbitrary',
      });
      expect(signal?.notificationId, notificationId);
    },
  );
  test('Foreground delivery dedupes IDs; every tap authorizes again without marking read', () async {
    await h.start();
    await h.push.enable();
    await h.push.receive(const PushSignal(notificationId));
    await h.push.receive(const PushSignal(notificationId));
    expect(h.push.notificationRevision, 1);
    expect(h.push.openRevision, 0);
    await h.push.receive(const PushSignal(notificationId, opened: true));
    await h.push.receive(const PushSignal(notificationId, opened: true));
    expect(h.push.openRevision, 2);
    expect(h.push.notificationRevision, 3);
    expect(
      h.api.calls.where((c) => c.path == '/api/notifications/$notificationId'),
      hasLength(3),
    );
    expect(
      h.api.calls.where(
        (c) => c.path.contains('/read') || c.path.contains('/acknowledge'),
      ),
      isEmpty,
    );
  });
  test('Revoked notification cannot open a private screen', () async {
    await h.start();
    h.api.denyNotification = true;
    await h.push.receive(const PushSignal(notificationId, opened: true));
    expect(h.push.openedNotificationId, isNull);
    expect(h.push.openRevision, 0);
    expect(h.push.error, isNotNull);
    expect(
      h.api.calls.where((c) => c.path.startsWith('/api/profiles/')),
      isEmpty,
    );
  });
  test(
    'A late notification response for A cannot display after switching to B',
    () async {
      await h.start();
      h.api.notificationGate = Completer<Json>();
      final receive = h.push.receive(
        const PushSignal(notificationId, opened: true),
      );
      await h.api.notificationEntered.future;
      await h.session.logout();
      await h.session.signIn('b@example.test', 'synthetic');
      h.api.notificationGate!.complete({'notification_id': notificationId});
      await receive;
      await h.flush();
      expect(h.push.openedNotificationId, isNull);
      expect(h.push.openRevision, 0);
      expect(h.push.error, isNull);
      expect(h.session.authenticated, isTrue);
    },
  );
  test('Cold-start tap waits for login and then checks the current recipient permission', () async {
    await h.start(signedIn: false);
    await h.push.receive(const PushSignal(notificationId, opened: true));
    expect(h.api.calls, isEmpty);
    await h.session.signIn('a@example.test', 'synthetic');
    await h.flush();
    expect(h.push.openedNotificationId, notificationId);
    expect(
      h.api.calls
          .singleWhere((c) => c.path == '/api/notifications/$notificationId')
          .bearer,
      'bearer-1',
    );
  });
  test('Existing device consent is restored only after login', () async {
    h.device.consented = true;
    await h.start(signedIn: false);
    expect(h.api.registrations, 0);
    await h.session.signIn('a@example.test', 'synthetic');
    await h.flush();
    expect(h.api.registrations, 1);
    expect(h.device.permissionCalls, 0);
  });
  test('Logout during initialization resets native consent before account B can opt in', () async {
    h.device.initializeGate = Completer<void>();
    final initialization = h.push.initialize();
    await h.session.signIn('a@example.test', 'synthetic');
    await h.session.logout();
    await h.session.signIn('b@example.test', 'synthetic');
    h.device.initializeGate!.complete();
    await initialization;
    await h.flush();
    expect(h.api.registrations, 0);
    expect(h.device.consented, isFalse);
    expect(h.push.enabled, isFalse);
  });
  testWidgets(
    'Authorized tap opens the in-app notification list with opt-in control',
    (tester) async {
      await h.start();
      await tester.pumpWidget(
        FamilyHealthApp(session: h.session, push: h.push),
      );
      await tester.pumpAndSettle();
      await h.push.receive(const PushSignal(notificationId, opened: true));
      await tester.pumpAndSettle();
      expect(find.text('Nhận thông báo trên thiết bị này'), findsOneWidget);
      expect(find.text('Chỉ chưa đọc'), findsOneWidget);
      expect(h.api.calls.where((c) => c.path.endsWith('/read')), isEmpty);
      await tester.pumpWidget(const SizedBox.shrink());
      h.close();
    },
  );
  testWidgets(
    'Foreground Push signals a new notification without leaving the current page',
    (tester) async {
      await h.start();
      await h.push.enable();
      await tester.pumpWidget(
        FamilyHealthApp(session: h.session, push: h.push),
      );
      await tester.pumpAndSettle();
      await h.push.receive(const PushSignal(notificationId));
      await tester.pumpAndSettle();
      expect(find.text('Chỉ chưa đọc'), findsNothing);
      expect(tester.widget<Badge>(find.byType(Badge)).isLabelVisible, isTrue);
      await tester.tap(find.byTooltip('Mở thông báo'));
      await tester.pumpAndSettle();
      expect(find.text('Chỉ chưa đọc'), findsOneWidget);
      await tester.pumpWidget(const SizedBox.shrink());
      h.close();
    },
  );
}
