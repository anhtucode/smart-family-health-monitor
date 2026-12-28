// Independent AOT entry point for the local simulator. Never included in lib/main.dart.
import 'dart:io';

import 'package:family_health/api.dart';
import 'package:family_health/device_qr.dart';
import 'package:family_health/main.dart' as app;
import 'package:family_health/profile.dart' show SignalChart;
import 'package:material_ui/material_ui.dart';

import 'native_check.dart'
    show elements, captureKey, capture, waitFor, shows, setField;

void selectTab(String label) {
  final element = elements<TabBar>().single;
  final bar = element.widget as TabBar;
  final index = bar.tabs.indexWhere((tab) => tab is Tab && tab.text == label);
  if (index < 0) throw StateError('Missing tab');
  DefaultTabController.of(element).animateTo(index);
}

void click(String label) {
  final text = elements<Text>().singleWhere(
    (e) => (e.widget as Text).data == label,
  );
  VoidCallback? action;
  text.visitAncestorElements((ancestor) {
    final w = ancestor.widget;
    if (w is ButtonStyleButton) action = w.onPressed;
    if (w is ListTile) action = w.onTap;
    return action == null;
  });
  if (action == null) throw StateError('No enabled action');
  action!();
}

List<String> labels() =>
    elements<Text>().map((e) => (e.widget as Text).data ?? '').toList();

void clickIcon(String tooltip) {
  final button = elements<IconButton>()
      .map((e) => e.widget as IconButton)
      .singleWhere((b) => b.tooltip == tooltip);
  if (button.onPressed == null) throw StateError('Disabled page action');
  button.onPressed!();
}

Future<void> main() async {
  final token = Platform.environment['FH_LOCAL_MONITOR'];
  if (token == null ||
      const String.fromEnvironment('API_BASE_URL') !=
          'https://localhost:8443') {
    exit(2);
  }
  void step(String s) =>
      File('progress.txt')
          .writeAsStringSync('$s\n', mode: FileMode.append, flush: true);
  var errors = 0;
  try {
    await app.main();
    FlutterError.onError = (_) => errors++;
    await waitFor(() => shows('Đăng nhập'));
    final liveApp =
        elements<app.FamilyHealthApp>().single.widget as app.FamilyHealthApp;
    final session = liveApp.session;
    session.api.token = token;
    session.user = object(await session.call('GET', '/api/auth/me'));
    runApp(RepaintBoundary(key: captureKey, child: liveApp));
    const name = 'Hồ sơ thử giám sát';
    await waitFor(() => shows(name));
    click(name);
    await waitFor(() => elements<TabBar>().isNotEmpty);
    selectTab('Quản lý');
    await waitFor(() => shows('Nhận bằng mã'));
    step('management');
    final code = await readDeviceImage(await File('claim.png').readAsBytes());
    click('Nhận bằng mã');
    await waitFor(() => shows('Nhận thiết bị'));
    setField('Mã nhận thiết bị', code);
    click('Lưu');
    await waitFor(() => shows('Gán vào hồ sơ'));
    step('claim');
    click('Gán vào hồ sơ');
    await waitFor(() => shows('Xác nhận gán'));
    click('Xác nhận gán');
    await waitFor(() => shows('Hủy gán'));
    step('assign');
    selectTab('Giám sát');
    await waitFor(() => shows('Bật giám sát') && shows('Đã dừng giám sát'));
    click('Bật giám sát');
    step('start');
    final rates = <String>{};
    await waitFor(() {
      if (!shows('Đang nhận số đo')) return false;
      final data = labels();
      rates.addAll(data.where((t) => RegExp(r'^\d+\.\d bpm$').hasMatch(t)));
      return rates.length >= 5 &&
          data.any((t) => RegExp(r'^\d+\.\d %$').hasMatch(t));
    });
    step('realtime');
    await capture('live.png');
    final profile = objects(await session.call('GET', '/api/profiles')).single;
    final path = '/api/profiles/${profile['profile_id']}';
    final state = object(await session.call('GET', '$path/monitoring'));
    final sessionId = object(state['session'])['session_id'] as String;
    final deadline = DateTime.now().add(const Duration(seconds: 70));
    while (true) {
      final page = object(
        await session.call(
          'GET',
          '$path/ppg/page',
          query: {'sessionId': sessionId},
        ),
      );
      if ((page['chunk_count'] as int? ?? 0) >= 28) break;
      if (DateTime.now().isAfter(deadline)) {
        throw StateError('Synthetic recording did not reach two pages');
      }
      await Future<void>.delayed(const Duration(seconds: 1));
    }
    click('Dừng giám sát');
    await waitFor(
      () => shows('Đã dừng giám sát') && shows('— bpm') && shows('— %'),
    );
    step('stop');
    selectTab('Lịch sử');
    await waitFor(() => labels().any((t) => t.contains('bpm •')));
    await capture('history.png');
    step('history');
    selectTab('Tín hiệu PPG');
    await waitFor(() => labels().any((t) => t.startsWith('Khối 0–24 •')));
    clickIcon('Trang khối sau');
    await waitFor(() => labels().any((t) => t.startsWith('Khối 25 •')));
    click(labels().singleWhere((t) => t.startsWith('Khối 25 •')));
    await waitFor(
      () =>
          shows('Tín hiệu khối 25') &&
          shows('RED — ADC thô') &&
          shows('IR — ADC thô'),
    );
    final charts = elements<SignalChart>()
        .map((e) => e.widget as SignalChart)
        .where((chart) => chart.raw)
        .toList();
    if (charts.length != 2 ||
        charts.any(
          (chart) =>
              chart.points.isEmpty ||
              chart.points.any((point) => point[chart.field] is! num),
        )) {
      throw StateError('Missing raw samples on the second page');
    }
    await capture('ppg-page-2.png');
    clickIcon('Trang khối trước');
    await waitFor(
      () =>
          labels().any((t) => t.startsWith('Khối 0–24 •')) &&
          !shows('Tín hiệu khối 25'),
    );
    step('ppg-pages');
    selectTab('Quản lý');
    await waitFor(() => shows('Hủy gán'));
    click('Hủy gán');
    await waitFor(() => shows('Gán vào hồ sơ') && !shows('Hủy gán'));
    if (errors > 0) throw StateError('Framework errors');
    step('unassign');
    exit(0);
  } catch (e) {
    step('failure ${e.runtimeType}');
    exit(1);
  }
}
