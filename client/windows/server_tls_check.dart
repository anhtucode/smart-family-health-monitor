// AOT check of the production bootstrap with no additional CA configured.
import 'dart:io';

import 'package:family_health/api.dart';
import 'package:family_health/main.dart' as app;

import 'native_check.dart' show elements, waitFor, shows;

Future<void> main() async {
  if (const String.fromEnvironment('API_BASE_URL') != 'https://localhost:8443' ||
      const String.fromEnvironment('API_CA_ASSET') != '') exit(2);
  var ok = false;
  try {
    await app.main();
    await waitFor(() => shows('Đăng nhập'));
    final live = elements<app.FamilyHealthApp>().single.widget as app.FamilyHealthApp;
    try {
      await live.session.api.request('GET', '/api/auth/me');
    } on ApiError catch (error) {
      ok = error.status == 0 && error.code == 'TLS_ERROR';
    }
    await File('tls-check.txt').writeAsString(ok ? 'project-ca-not-trusted' : 'failed');
  } catch (_) {
    await File('tls-check.txt').writeAsString('failed');
  }
  exit(ok ? 0 : 1);
}
