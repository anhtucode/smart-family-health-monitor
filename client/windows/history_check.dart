// Separate AOT test entry point for synthetic history and in-app notifications.
import 'dart:io';

import 'package:family_health/api.dart';
import 'package:family_health/main.dart' as app;
import 'package:family_health/profile.dart';
import 'package:family_health/screens.dart';
import 'package:material_ui/material_ui.dart';

import 'native_check.dart' show elements, captureKey, capture, waitFor, shows;
import 'monitor_check.dart' show labels;

void click(String label) {
  final text = elements<Text>().firstWhere((e) => (e.widget as Text).data == label);
  VoidCallback? action;
  text.visitAncestorElements((ancestor) {
    final w = ancestor.widget;
    if (w is ButtonStyleButton) action = w.onPressed;
    if (w is ListTile) action = w.onTap;
    if (w is ChoiceChip && w.onSelected != null) action = () => w.onSelected!(true);
    return action == null;
  });
  if (action == null) throw StateError('No enabled action');
  action!();
}

Future<void> main() async {
  final token = Platform.environment['FH_HISTORY_BEARER'];
  final profile = Platform.environment['FH_HISTORY_PROFILE'];
  if (token == null || profile == null ||
      const String.fromEnvironment('API_BASE_URL') != 'https://localhost:8443') exit(2);
  void step(String s) => File('progress.txt').writeAsStringSync('$s\n', mode: FileMode.append, flush: true);
  var errors = 0;
  var ok = false;
  try {
    await app.main();
    FlutterError.onError = (_) => errors++;
    await waitFor(() => shows('Đăng nhập'));
    final liveApp = elements<app.FamilyHealthApp>().single.widget as app.FamilyHealthApp;
    final session = liveApp.session;
    session.api.token = token;
    session.user = object(await session.call('GET', '/api/auth/me'));
    Future<void> showPage(Widget page) async {
      runApp(RepaintBoundary(key: captureKey, child: MaterialApp(home: Scaffold(body: page))));
      await WidgetsBinding.instance.endOfFrame;
    }
    bool contains(String s) => labels().any((t) => t.contains(s));
    void toggle(String label) {
      final w = elements<SwitchListTile>().map((e) => e.widget as SwitchListTile)
          .singleWhere((w) => w.title is Text && (w.title as Text).data == label);
      w.onChanged!(!w.value);
    }
    await showPage(HistoryPage(session: session, profile: profile));
    await waitFor(() => shows('50 / 52 mẫu hợp lệ') && shows('Chi tiết số đo · Trang 1'));
    if (!shows('75.0 bpm') || !shows('97.0 %')) throw StateError('Incorrect summary');
    step('summary');
    await capture('history-summary.png');
    click('Cũ hơn');
    await waitFor(() => shows('Chi tiết số đo · Trang 2') && !shows('Cũ hơn'));
    if (labels().where((s) => s.contains('bpm •')).length != 2) throw StateError('Second page');
    step('older');
    click('Mới hơn');
    await waitFor(() => shows('Chi tiết số đo · Trang 1') && shows('Cũ hơn'));
    if (labels().where((s) => s.contains('bpm •')).length != 50) throw StateError('First page');
    step('newer');
    click('7 ngày');
    await waitFor(() => shows('Trung bình theo từng giờ') && shows('50 / 52 mẫu hợp lệ'));
    step('seven-days');
    await showPage(ProfileAlerts(session: session, profile: profile));
    await waitFor(() => shows('Không có cảnh báo trong danh sách này.'));
    toggle('Chỉ cảnh báo đang mở');
    const alert = 'Chỉ số vượt quy tắc đã cấu hình';
    await waitFor(() => shows(alert));
    click(alert);
    await waitFor(() => shows('Thiếu số đo hợp lệ') && contains('Ngưỡng trên 65.0 bpm'));
    step('alert-detail');
    await capture('alert-detail.png');
    await showPage(NotificationsPage(session: session));
    await waitFor(() => shows(alert) && contains('Chưa đọc'));
    click(alert);
    await waitFor(() => contains('Đã đọc'));
    step('read');
    final menu = elements<PopupMenuButton<String>>().map((e) => e.widget as PopupMenuButton<String>)
        .singleWhere((w) => w.tooltip == 'Thao tác thông báo');
    menu.onSelected!('ack');
    await waitFor(() => contains('Đã xác nhận'));
    step('acknowledged');
    await capture('notification-acknowledged.png');
    toggle('Chỉ chưa đọc');
    await waitFor(() => shows('Không có thông báo trong danh sách này.'));
    step('unread-filter');
    step('complete');
    if (errors != 0) throw StateError('Flutter render errors');
    ok = true;
  } catch (e) {
    step('failure ${e.runtimeType}');
  }
  exit(ok ? 0 : 1);
}
