// Run only via tools/live_history_check.py with an isolated synthetic profile.
import 'dart:async';
import 'dart:io';

import 'package:family_health/api.dart';
import 'package:family_health/profile.dart';
import 'package:family_health/screens.dart';
import 'package:family_health/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

class _LiveBinding extends AutomatedTestWidgetsFlutterBinding {
  @override
  bool get overrideHttpClient => false;
}

// Use real I/O timers while the widget scheduler is under the test clock.
class _LiveApi extends NativeHealthApi {
  _LiveApi()
    : super(
        Uri.parse('https://localhost:8443'),
        trustedCa: File('../output/local-ca.pem').readAsBytesSync(),
      );
  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) => Zone.root.run(
    () => super.request(method, path, body: body, query: query),
  );
}

void main() {
  _LiveBinding();
  testWidgets(
    'History reads real MQTT samples and traverses both HTTPS pages',
    (tester) async {
      final api = Zone.root.run(() => _LiveApi())
        ..token = Platform.environment['FH_HISTORY_BEARER']!;
      final session = AppSession(api);
      addTearDown(session.dispose);
      final profile = Platform.environment['FH_HISTORY_PROFILE']!;
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: HistoryPage(session: session, profile: profile),
          ),
        ),
      );
      Future<void> waitFor(String label) async {
        final deadline = DateTime.now().add(const Duration(seconds: 35));
        while (find.text(label).evaluate().isEmpty &&
            DateTime.now().isBefore(deadline)) {
          await tester.runAsync(
            () => Future<void>.delayed(const Duration(milliseconds: 100)),
          );
          await tester.pump(const Duration(milliseconds: 100));
          if (find.text('Thử lại').evaluate().isNotEmpty)
            fail('HTTPS request failed loading $label');
        }
        expect(find.text(label), findsOneWidget);
      }

      await waitFor('50 / 52 mẫu hợp lệ');
      expect(find.text('75.0 bpm'), findsOneWidget);
      expect(find.text('97.0 %'), findsOneWidget);
      expect(find.text('Chưa có dữ liệu biểu đồ.'), findsNothing);
      await waitFor('Chi tiết số đo · Trang 1');
      await waitFor('Biểu đồ từng mẫu trên trang');
      expect(find.textContaining('bpm •'), findsNWidgets(50));
      Future<void> navigate(String label) async {
        final button = find.text(label).first;
        await tester.ensureVisible(button);
        await tester.pumpAndSettle();
        await tester.tap(button);
        await tester.pump();
      }

      await navigate('Cũ hơn');
      await waitFor('Mới hơn');
      expect(find.textContaining('bpm •'), findsNWidgets(2));
      expect(find.text('Cũ hơn'), findsNothing);
      await navigate('Mới hơn');
      await waitFor('Biểu đồ từng mẫu trên trang');
      expect(find.textContaining('bpm •'), findsNWidgets(50));
      await navigate('7 ngày');
      await waitFor('Trung bình theo từng giờ');
      await waitFor('Biểu đồ từng mẫu trên trang');
      expect(find.text('50 / 52 mẫu hợp lệ'), findsOneWidget);
      expect(find.text('Chưa có dữ liệu biểu đồ.'), findsNothing);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: ProfileAlerts(session: session, profile: profile),
          ),
        ),
      );
      await waitFor('Không có cảnh báo trong danh sách này.');
      await navigate('Chỉ cảnh báo đang mở');
      const alert = 'Chỉ số vượt quy tắc đã cấu hình';
      await waitFor(alert);
      await navigate(alert);
      await tester.pumpAndSettle();
      expect(find.text('Thiếu số đo hợp lệ'), findsOneWidget);
      expect(find.textContaining('Ngưỡng trên 65.0 bpm'), findsOneWidget);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(body: NotificationsPage(session: session)),
        ),
      );
      await waitFor(alert);
      expect(find.textContaining('Chưa đọc'), findsOneWidget);
      await navigate(alert);
      Future<void> waitForState(String state) async {
        final deadline = DateTime.now().add(const Duration(seconds: 25));
        while (find.textContaining(state).evaluate().isEmpty &&
            DateTime.now().isBefore(deadline)) {
          await tester.runAsync(
            () => Future<void>.delayed(const Duration(milliseconds: 100)),
          );
          await tester.pump(const Duration(milliseconds: 100));
        }
        expect(find.textContaining(state), findsOneWidget);
      }

      await waitForState('Đã đọc');
      await tester.tap(find.byTooltip('Thao tác thông báo'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Xác nhận đã xem'));
      await waitForState('Đã xác nhận');
      await navigate('Chỉ chưa đọc');
      await waitFor('Không có thông báo trong danh sách này.');
      await tester.pumpWidget(const SizedBox.shrink());
    },
    timeout: const Timeout(Duration(minutes: 3)),
  );
}
