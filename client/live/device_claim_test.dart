// Invoked only by tools/live_history_check.py. Inject the file selection,
// then exercise the actual Flutter image decoder and the HTTPS client.
import 'dart:async';
import 'dart:io';

import 'package:family_health/api.dart';
import 'package:family_health/management.dart';
import 'package:family_health/session.dart';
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
  _Binding();
  testWidgets(
    'Read a private enrollment QR and assign the claimed device to the selected profile',
    (tester) async {
      final api = Zone.root.run(() => _Api())
        ..token = Platform.environment['FH_HISTORY_BEARER']!;
      final session = AppSession(api);
      final profile = Platform.environment['FH_HISTORY_PROFILE']!;
      final serial = Platform.environment['FH_QR_SERIAL']!;
      final bytes = File(Platform.environment['FH_QR_PATH']!).readAsBytesSync();
      tester.view.physicalSize = const Size(1250, 960);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: ManagementPage(
              session: session,
              profile: profile,
              name: 'Hồ sơ kiểm thử QR',
              rights: const {'MANAGE_DEVICE': true},
              chooseQr: () async => bytes,
            ),
          ),
        ),
      );
      Future<void> waitFor(String label) async {
        final end = DateTime.now().add(const Duration(seconds: 35));
        while (find.text(label).evaluate().isEmpty &&
            DateTime.now().isBefore(end)) {
          await tester.runAsync(
            () => Future<void>.delayed(const Duration(milliseconds: 100)),
          );
          await tester.pump(const Duration(milliseconds: 100));
          if (find.text('Thử lại').evaluate().isNotEmpty ||
              find.textContaining('Không đọc được mã').evaluate().isNotEmpty)
            fail('QR step failed at $label');
        }
        expect(find.text(label), findsOneWidget);
      }

      Future<void> tap(String label) async {
        await waitFor(label);
        await tester.pump(const Duration(milliseconds: 350));
        await tester.tap(find.text(label));
        await tester.pump();
      }

      await tap('Chọn ảnh QR');
      await tap('Hủy');
      await tester.pumpAndSettle();
      expect(find.text(serial), findsNothing);
      await tap('Chọn ảnh QR');
      await tap('Nhận thiết bị');
      await waitFor(serial);
      await tap('Gán vào hồ sơ');
      await waitFor('Gán thiết bị $serial cho hồ sơ Hồ sơ kiểm thử QR?');
      await tap('Xác nhận gán');
      await waitFor('Đang gán: $serial');
      await tester.pumpWidget(const SizedBox.shrink());
      session.dispose();
    },
    timeout: const Timeout(Duration(minutes: 3)),
  );
}
