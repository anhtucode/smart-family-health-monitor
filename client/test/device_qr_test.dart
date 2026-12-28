import 'dart:async';
import 'dart:typed_data';

import 'package:family_health/api.dart';
import 'package:family_health/device_code.dart';
import 'package:family_health/device_qr.dart';
import 'package:family_health/management.dart';
import 'package:family_health/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import '../tool/enrollment_qr.dart' show qrPng;
import 'app_test.dart' show FakeApi;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final token = 'A_9-' + 'b' * 39;

  test(
    'A generated PNG decodes to precisely the one-time enrollment token',
    () async {
      final bytes = qrPng('$enrollmentPrefix$token');
      expect(await readDeviceImage(bytes), token);
    },
  );
  test(
    'Foreign codes, URLs and invalid device QR payloads are rejected locally',
    () async {
      for (final value in [
        token,
        'https://example.test/$token',
        '${enrollmentPrefix}${token}x',
        '${enrollmentPrefix}invalid',
      ]) {
        await expectLater(
          readDeviceImage(qrPng(value)),
          throwsA(isA<ApiError>()),
        );
      }
      await expectLater(
        readDeviceImage(Uint8List(128)),
        throwsA(isA<ApiError>()),
      );
      await expectLater(
        readDeviceImage(Uint8List(8 * 1024 * 1024 + 1)),
        throwsA(isA<ApiError>()),
      );
    },
  );
  testWidgets(
    'Switching accounts while selecting a QR never claims for the next user',
    (tester) async {
      final api = FakeApi()..token = 'first';
      final session = AppSession(api);
      addTearDown(session.dispose);
      final chosen = Completer<Uint8List?>();
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: ManagementPage(
              session: session,
              profile: FakeApi.profile,
              name: 'Test',
              rights: const {'MANAGE_DEVICE': true},
              chooseQr: () => chosen.future,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text('Chọn ảnh QR'));
      await tester.pump();
      api.token = 'second';
      chosen.complete(qrPng('$enrollmentPrefix$token'));
      await tester.pumpAndSettle();
      expect(find.text('Nhận thiết bị từ ảnh QR?'), findsNothing);
      expect(api.calls, isNot(contains('POST /api/devices/claim')));
    },
  );
}
