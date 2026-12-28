// Independent AOT entry point. Uses a synthetic profile and UI callbacks.
import 'dart:convert';
import 'dart:io';

import 'package:family_health/api.dart';
import 'package:family_health/main.dart' as app;
import 'package:material_ui/material_ui.dart';

import 'native_check.dart' show elements, captureKey, capture, waitFor, shows, setField;
import 'monitor_check.dart' show click, selectTab;

Future<void> main() async {
  final token = Platform.environment['FH_RULES_BEARER'];
  final profile = Platform.environment['FH_RULES_PROFILE'];
  if (token == null || profile == null ||
      const String.fromEnvironment('API_BASE_URL') != 'https://localhost:8443') exit(2);
  void step(String value) => File('progress.txt').writeAsStringSync('$value\n', mode: FileMode.append, flush: true);
  var ok = false;
  var errors = 0;
  try {
    await app.main();
    FlutterError.onError = (_) => errors++;
    await waitFor(() => shows('Đăng nhập'));
    final liveApp = elements<app.FamilyHealthApp>().single.widget as app.FamilyHealthApp;
    final session = liveApp.session;
    session.api.token = token;
    session.user = object(await session.call('GET', '/api/auth/me'));
    runApp(RepaintBoundary(key: captureKey, child: liveApp));
    await waitFor(() => shows('Hồ sơ thử quy tắc Windows'));
    click('Hồ sơ thử quy tắc Windows');
    await waitFor(() => shows('Quản lý'));
    selectTab('Quản lý');
    await waitFor(() => shows('Thêm quy tắc'));
    step('management');
    click('Thêm quy tắc');
    await waitFor(() => shows('Thêm quy tắc cảnh báo'));
    setField('Ngưỡng trên (có thể bỏ trống)', '65');
    setField('Thời gian duy trì (giây)', '0');
    click('Lưu');
    await waitFor(() => shows('HEART_RATE • Bật'));
    final path = '/api/profiles/$profile/alert-rules';
    final created = objects(await session.call('GET', path)).single;
    if (created['version'] != 1 || created['max_value'] != 65 || created['enabled'] != true) {
      throw StateError('Created rule mismatch');
    }
    step('created');
    await capture('rule-created.png');
    final tile = elements<ListTile>().map((e) => e.widget as ListTile)
        .singleWhere((w) => w.title is Text && (w.title as Text).data == 'HEART_RATE • Bật');
    (tile.trailing as IconButton).onPressed!();
    await waitFor(() => shows('Sửa quy tắc'));
    setField('Ngưỡng trên (có thể bỏ trống)', '70');
    setField('Thời gian duy trì (giây)', '5');
    final toggle = elements<SwitchListTile>().map((e) => e.widget as SwitchListTile)
        .singleWhere((w) => w.title is Text && (w.title as Text).data == 'Bật quy tắc');
    toggle.onChanged!(false);
    click('Lưu');
    await waitFor(() => shows('HEART_RATE • Tắt'));
    final edited = objects(await session.call('GET', path)).single;
    if (edited['rule_id'] != created['rule_id'] || edited['version'] != 2 ||
        edited['max_value'] != 70 || edited['duration_seconds'] != 5 || edited['enabled'] != false) {
      throw StateError('Edited rule mismatch');
    }
    step('edited-disabled');
    await capture('rule-disabled.png');
    await File('rule.json').writeAsString(jsonEncode({'rule_id': edited['rule_id']}));
    if (errors != 0) throw StateError('Flutter errors');
    step('complete');
    ok = true;
  } catch (e) {
    step('failure ${e.runtimeType}');
  }
  exit(ok ? 0 : 1);
}
