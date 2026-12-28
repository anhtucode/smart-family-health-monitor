// Invoked by tools/live_monitoring_check.py with a disposable simulator.
import 'dart:async';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:family_health/api.dart';
import 'package:family_health/profile.dart';
import 'package:family_health/session.dart';

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

class _Binding extends AutomatedTestWidgetsFlutterBinding {
  @override
  bool get overrideHttpClient => false;
}

class _Api extends NativeHealthApi {
  _Api()
    : super(
        Uri.parse('https://localhost:8443'),
        trustedCa: File('../output/local-ca.pem').readAsBytesSync(),
      );
  final received = <String>{};
  bool stopped = false;
  int snapshots = 0;

  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) {
    if (path.endsWith('/measurements/latest')) snapshots++;
    return Zone.root.run(
      () => super.request(method, path, body: body, query: query),
    );
  }

  @override
  Stream<Json> monitor(String profile) => super.monitor(profile).map((frame) {
    if (frame['data_state'] == 'CURRENT') {
      final m = object(frame['live_measurement']);
      if (m['quality'] == 'VALID' && m['measured_at'] != null)
        received.add(m['measured_at'].toString());
    }
    if (received.isNotEmpty && frame['data_state'] == 'STOPPED') stopped = true;
    return frame;
  });
}

void main() {
  _Binding();
  setUpAll(() async {
    final fonts = FontLoader('Roboto')
      ..addFont(rootBundle.load('assets/fonts/Roboto-Regular.ttf'))
      ..addFont(rootBundle.load('assets/fonts/Roboto-Bold.ttf'));
    await fonts.load();
    final icons = FontLoader('MaterialIcons')
      ..addFont(rootBundle.load('fonts/MaterialIcons-Regular.otf'));
    await icons.load();
  });
  testWidgets(
    'Flutter START, WSS measurements, STOP, history, PPG and unassign',
    (tester) async {
      final env = Platform.environment;
      final run = env['FH_MONITOR_RUN']!;
      if (!RegExp(r'^[a-f0-9]{32}$').hasMatch(run))
        throw StateError('Use the local runner');
      final profile = env['FH_MONITOR_PROFILE']!;
      final api = Zone.root.run(() => _Api())..token = env['FH_MONITOR_TOKEN']!;
      final session = AppSession(api);
      final key = GlobalKey();
      tester.view.physicalSize = const Size(1050, 820);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      Future<void> tick() async {
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 100)),
        );
        await tester.pump(const Duration(milliseconds: 100));
      }

      Future<void> wait(String step, bool Function() ready) async {
        final end = DateTime.now().add(const Duration(seconds: 30));
        while (!ready()) {
          if (DateTime.now().isAfter(end) ||
              find.text('Thử lại').evaluate().isNotEmpty) {
            fail(
              'Failed at $step. Distinct WSS timestamps: ${api.received.length}',
            );
          }
          await tick();
        }
      }

      Future<void> tap(Finder target) async {
        await wait('locating $target', () => target.evaluate().isNotEmpty);
        await tester.ensureVisible(target.first);
        await tester.pump(const Duration(milliseconds: 400));
        await tester.tap(target.first);
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 450));
      }

      Future<void> capture(String stage) async {
        await tester.pump(const Duration(milliseconds: 350));
        await tester.runAsync(() async {
          final boundary =
              key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
          final image = await boundary.toImage();
          try {
            final data = await image.toByteData(format: ui.ImageByteFormat.png);
            await File('../.runtime/local-stack/monitor-$run/$stage.png')
                .writeAsBytes(data!.buffer.asUint8List());
          } finally {
            image.dispose();
          }
        });
      }

      try {
        await tester.pumpWidget(
          RepaintBoundary(
            key: key,
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: ThemeData(
                fontFamily: 'Roboto',
                useMaterial3: true,
                colorScheme: ColorScheme.fromSeed(
                  seedColor: const Color(0xFF087F8C),
                ),
                scaffoldBackgroundColor: const Color(0xFFF5F8FA),
              ),
              home: ProfileScreen(
                session: session,
                profile: {'profile_id': profile, 'full_name': 'Hồ sơ mô phỏng'},
              ),
            ),
          ),
        );
        await wait(
          'simulator online',
          () => find
              .text('Thiết bị mô phỏng • dữ liệu tổng hợp')
              .evaluate()
              .isNotEmpty,
        );
        await tap(find.text('Bật giám sát'));
        await wait(
          'streaming consecutive samples',
          () =>
              api.received.length >= 6 &&
              find.text('Đang nhận số đo').evaluate().isNotEmpty,
        );
        expect(api.snapshots, 1);
        expect(find.textContaining(RegExp(r'^\d+\.\d bpm$')), findsOneWidget);
        expect(find.textContaining(RegExp(r'^\d+\.\d %$')), findsOneWidget);
        await capture('live');
        await tap(find.text('Dừng giám sát'));
        await wait(
          'STOP acknowledged on stream',
          () =>
              api.stopped &&
              find.text('Đã dừng giám sát').evaluate().isNotEmpty,
        );
        expect(find.text('— bpm'), findsOneWidget);
        expect(find.text('— %'), findsOneWidget);
        expect(api.snapshots, 1);
        await tester.pump(const Duration(seconds: 4));
        await capture('stopped');
        await tap(find.text('Lịch sử'));
        await wait(
          'persisted history',
          () => find
              .textContaining(RegExp(r'^[1-9]\d* / \d+ mẫu hợp lệ$'))
              .evaluate()
              .isNotEmpty,
        );
        await wait(
          'history detail rows',
          () => find.textContaining('bpm •').evaluate().isNotEmpty,
        );
        await capture('history');
        await tap(find.text('Tín hiệu PPG'));
        await tap(find.textContaining('mẫu đã lưu'));
        // The first chunk can be a partial second. Show a full cycle.
          await tap(find.text('Đã lưu').at(1));
        await wait(
          'red and infrared',
          () => find.byType(SignalChart).evaluate().length == 2,
        );
        for (final chart in tester.widgetList<SignalChart>(
          find.byType(SignalChart),
        )) {
          expect(chart.points.length, greaterThanOrEqualTo(90));
          expect(chart.points.every((p) => p[chart.field] is num), isTrue);
        }
        await capture('ppg');
        await tap(find.text('Quản lý'));
        await tap(find.text('Hủy gán'));
        await wait(
          'unassigned',
          () =>
              find.text('Gán vào hồ sơ').evaluate().isNotEmpty &&
              find.text('Hủy gán').evaluate().isEmpty,
        );
      } finally {
        await tester.pumpWidget(const SizedBox.shrink());
        session.dispose();
        await tester.pump(const Duration(seconds: 5));
        await tester.pump(const Duration(seconds: 15));
      }
    },
    timeout: const Timeout(Duration(minutes: 4)),
  );
}
