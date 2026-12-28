// Actual NativeHealthApi -> local HTTPS/WSS Backend -> PostgreSQL smoke check.
// Uses synthetic accounts only. This is not a Flutter native UI build.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import '../client/lib/api.dart';

final passed = <String>[];
void check(bool value, String name) {
  if (!value) throw StateError(name);
  passed.add(name);
  stdout.writeln('PASS $name');
}

Future<void> denied(Future<dynamic> future, int status, String name) async {
  try {
    await future;
  } on ApiError catch (error) {
    check(error.status == status, name);
    return;
  }
  throw StateError(name);
}

String random() {
  final rng = Random.secure();
  return List.generate(24, (_) => rng.nextInt(256).toRadixString(16).padLeft(2, '0')).join();
}

Future<Json> register(NativeHealthApi api) async {
  final email = 'local-check-${random()}@example.test';
  final password = random();
  final account = object(await api.request('POST', '/api/auth/register', body: {
    'email': email, 'password': password, 'displayName': 'Kiểm tra runtime tổng hợp',
  }));
  final login = object(await api.request('POST', '/api/auth/login', body: {
    'email': email, 'password': password,
  }));
  api.token = login['access_token'] as String;
  return {'user_id': account['user_id'], 'email': email};
}

Future<void> main() async {
  final ca = await File('output/local-ca.pem').readAsBytes();
  final uri = Uri.parse('https://localhost:8443');
  final owner = NativeHealthApi(uri, trustedCa: ca);
  final viewer = NativeHealthApi(uri, trustedCa: ca);
  final untrusted = NativeHealthApi(uri);
  StreamSubscription<Json>? subscription;
  try {
    try {
      await untrusted.request('GET', '/api/auth/me');
      throw StateError('Untrusted development CA accepted');
    } on ApiError catch (error) {
      check(error.code == 'TLS_ERROR', 'Untrusted CA rejected by actual Dart TLS client');
    }
    await denied(owner.request('GET', '/api/profiles'), 401, 'Unauthenticated REST request rejected');
    await register(owner);
    final person = await register(viewer);
    final me = object(await owner.request('GET', '/api/auth/me'));
    check(me['knowledge_admin'] == false, 'Native client authenticates without gaining Knowledge Admin');
    final profile = object(await owner.request('POST', '/api/profiles', body: {
      'fullName': 'Hồ sơ kiểm thử tổng hợp, không có dữ liệu người thật',
    }))['profile_id'] as String;
    await denied(viewer.request('GET', '/api/profiles/$profile'), 403, 'Foreign profile denied before grant');
    await owner.request('PUT', '/api/profiles/$profile/grants', body: {
      'viewerEmail': person['email'], 'canViewHealth': true, 'canReceiveAlert': false,
      'canManageAlert': false, 'canManageProfile': false, 'canManageDevice': false,
    });
    check(object(await viewer.request('GET', '/api/profiles/$profile'))['profile_id'] == profile,
        'Current grant permits REST read without relogin');
    await denied(viewer.request('PATCH', '/api/profiles/$profile', body: {'fullName':'Forbidden'}),
        403, 'VIEW_HEALTH does not grant profile editing');
    final first = Completer<Json>();
    final revoked = Completer<ApiError>();
    subscription = viewer.monitor(profile).listen((frame) {
      if (!first.isCompleted) first.complete(frame);
    }, onError: (Object error) {
      if (!first.isCompleted) first.completeError(error);
      if (error is ApiError && !revoked.isCompleted) revoked.complete(error);
    });
    final frame = await first.future.timeout(const Duration(seconds: 15));
    check(frame['live_measurement'] == null, 'Actual WSS snapshot does not invent health measurements');
    await owner.request('DELETE', '/api/profiles/$profile/grants/${person['user_id']}');
    final error = await revoked.future.timeout(const Duration(seconds: 10));
    check(error.status == 403, 'Actual WSS stream closes after grant revocation');
    await denied(viewer.request('GET', '/api/profiles/$profile'), 403,
        'Revoked bearer cannot continue REST reads');
    await owner.request('POST', '/api/auth/logout');
    await denied(owner.request('GET', '/api/auth/me'), 401, 'Logged-out token rejected by running Backend');
    final report = {
      'generated_at': DateTime.now().toUtc().toIso8601String(),
      'checks_passed': passed.length, 'checks': passed,
      'actual_https': true, 'actual_wss': true, 'actual_postgresql': true,
      'data': 'synthetic accounts/profile only; no real health data',
      'flutter_native_ui_built': false, 'physical_sensor_tested': false,
      'complete_system': false,
    };
    await File('output/local-client-verification.json').writeAsString('${const JsonEncoder.withIndent('  ').convert(report)}\n');
  } catch (error) {
    stderr.writeln('Live client check failed (${error is ApiError ? '${error.status}/${error.code}' : error.runtimeType}).');
    exitCode = 1;
  } finally {
    await subscription?.cancel();
    for (final api in [owner, viewer]) {
      if (api.token != null) {
        try { await api.request('POST', '/api/auth/logout'); } catch (_) {}
      }
      api.dispose();
    }
    untrusted.dispose();
  }
}
