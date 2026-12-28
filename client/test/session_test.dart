import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:family_health/api.dart';
import 'package:family_health/session.dart';

import 'app_test.dart' show FakeApi;

class SwitchingApi extends FakeApi {
  final delayed = Completer<dynamic>();
  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    if (path == '/api/delayed') return delayed.future;
    if (path == '/api/auth/login') {
      final email = object(body)['email'];
      return {
        'access_token': 'token-$email',
        'expires_at': DateTime.now()
            .add(const Duration(hours: 1))
            .toUtc()
            .toIso8601String(),
        'user': {'user_id': email, 'email': email},
      };
    }
    return super.request(method, path, body: body, query: query);
  }
}

void main() {
  test(
    'A late unauthorized response for account A cannot log out account B',
    () async {
      final api = SwitchingApi();
      final session = AppSession(api);
      addTearDown(session.dispose);
      await session.signIn('a@example.test', 'test');
      final request = session.call('GET', '/api/delayed');
      final expected = expectLater(
        request,
        throwsA(isA<ApiError>().having((e) => e.status, 'status', 401)),
      );
      await session.signIn('b@example.test', 'test');
      api.delayed.completeError(
        const ApiError(401, 'UNAUTHORIZED', 'Old session'),
      );
      await expected;
      expect(session.user?['user_id'], 'b@example.test');
      expect(session.authenticated, isTrue);
    },
  );
  test('A late successful response cannot expose account A data after switching to B', () async {
    final api = SwitchingApi();
    final session = AppSession(api);
    addTearDown(session.dispose);
    await session.signIn('a@example.test', 'test');
    final request = session.call('GET', '/api/delayed');
    final expected = expectLater(
      request,
      throwsA(isA<ApiError>().having((e) => e.code, 'code', 'SESSION_CHANGED')),
    );
    await session.signIn('b@example.test', 'test');
    api.delayed.complete({'private': 'account A'});
    await expected;
    expect(session.user?['user_id'], 'b@example.test');
  });
}
