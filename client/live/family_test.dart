// Invoked by tools/live_family_check.py against the project-only HTTPS stack.
import 'dart:async';
import 'dart:io';
import 'dart:math';

import 'package:family_health/api.dart';
import 'package:family_health/main.dart';
import 'package:family_health/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

class _Binding extends AutomatedTestWidgetsFlutterBinding {
  @override
  bool get overrideHttpClient => false;
}

class _LocalApi extends NativeHealthApi {
  _LocalApi()
    : super(
        Uri.parse('https://localhost:8443'),
        trustedCa: File('../output/local-ca.pem').readAsBytesSync(),
      );
  int pending = 0;
  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    pending++;
    try {
      return await Zone.root.run(
        () => super.request(method, path, body: body, query: query),
      );
    } finally {
      pending--;
    }
  }
}

void main() {
  _Binding();
  testWidgets(
    'Two local accounts exercise family roles, independent grants and revocation',
    (tester) async {
      final run = Platform.environment['FH_FAMILY_FIXTURE']!;
      if (!RegExp(r'^[a-f0-9]{32}$').hasMatch(run))
        throw StateError('Use the local family runner.');
      final owner = 'owner-$run@example.test',
          viewer = 'viewer-$run@example.test';
      final rng = Random.secure();
      final passwords = {
        for (final email in [owner, viewer])
          email: List.generate(
            24,
            (_) => rng.nextInt(256).toRadixString(16).padLeft(2, '0'),
          ).join(),
      };
      final api = Zone.root.run(() => _LocalApi());
      final session = AppSession(api);
      tester.view.physicalSize = const Size(1250, 960);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      var step = 'startup';

      Future<void> settle() async {
        final end = DateTime.now().add(const Duration(seconds: 45));
        for (var quiet = 0; quiet < 7;) {
          await tester.pump(const Duration(milliseconds: 120));
          if (api.pending > 0) {
            quiet = 0;
            await tester.runAsync(
              () => Future<void>.delayed(const Duration(milliseconds: 75)),
            );
          } else {
            quiet++;
          }
          if (DateTime.now().isAfter(end)) fail('Timed out during $step');
        }
      }

      Future<void> tapFinder(Finder finder) async {
        expect(finder, findsOneWidget, reason: step);
        if (finder.hitTestable().evaluate().isEmpty) {
          await tester.ensureVisible(finder);
          await settle();
        }
        await tester.tap(finder);
        await settle();
      }

      Future<void> tap(String label) async {
        step = label;
        await tapFinder(find.text(label));
      }

      Future<void> back() async {
        step = 'back';
        await tapFinder(find.byType(BackButton));
      }

      Future<void> input(String action, String value) async {
        await tap(action);
        await tester.enterText(find.byType(TextFormField), value);
        await tap('Lưu');
      }

      Future<void> login(String email, {String? register}) async {
        if (register != null) {
          await tap('Chưa có tài khoản? Đăng ký');
          await tester.enterText(
            find.widgetWithText(TextFormField, 'Họ và tên'),
            register,
          );
        }
        await tester.enterText(
          find.widgetWithText(TextFormField, 'Email'),
          email,
        );
        await tester.enterText(
          find.widgetWithText(TextFormField, 'Mật khẩu'),
          passwords[email]!,
        );
        await tap(register == null ? 'Đăng nhập' : 'Tạo tài khoản');
        expect(session.authenticated, isTrue);
        expect(session.user?['email'], email);
        expect(find.text('Tạo hồ sơ'), findsOneWidget);
      }

      Future<void> logout() async {
        await tap('Tài khoản');
        await tap('Đăng xuất');
        expect(find.text('Đăng nhập'), findsOneWidget);
        expect(api.token, isNull);
      }

      await tester.pumpWidget(FamilyHealthApp(session: session));
      await settle();
      try {
        await login(viewer, register: 'Người xem thử');
        await logout();
        await login(owner, register: 'Chủ nhóm thử');
        await tap('Tài khoản');
        await input('Đổi tên hiển thị', 'Chủ nhóm đã sửa');
        expect(find.text('Chủ nhóm đã sửa'), findsOneWidget);
        await tap('Gia đình');
        await input('Tạo gia đình', 'Nhóm đầu tiên');
        await tap('Nhóm đầu tiên');
        expect(
          tester
              .widget<OutlinedButton>(
                find.widgetWithText(OutlinedButton, 'Rời gia đình'),
              )
              .onPressed,
          isNull,
        );
        await input('Đổi tên gia đình', 'Nhóm thử');
        await input('Mời thành viên', viewer);
        final code = tester
            .widget<SelectableText>(
              find.byKey(const ValueKey('invitation-code')),
            )
            .data!;
        expect(code.isNotEmpty && !code.contains(' '), isTrue);
        await tap('Đóng');
        await back();
        await tap('Hồ sơ sức khỏe');
        await input('Tạo hồ sơ', 'Hồ sơ mới');
        await tap('Hồ sơ mới');
        await tap('Quản lý');
        await input('Đổi tên hồ sơ', 'Hồ sơ chia sẻ');
        await tap('Liên kết gia đình');
        await tap('Nhóm thử');
        await back();
        await logout();
        await login(viewer);
        await tap('Gia đình');
        await input('Nhập mã lời mời', code);
        await tap('Nhóm thử');
        expect(
          find.text('Gia đình chưa có hồ sơ bạn được cấp quyền.'),
          findsOneWidget,
        );
        expect(find.text('Mời thành viên'), findsNothing);
        await back();
        await logout();

        await login(owner);
        await tap('Gia đình');
        await tap('Nhóm thử');
        await tap('Thành viên');
        await tap('Quản lý');
        expect(find.text('Quản lý'), findsOneWidget);
        await back();
        await logout();
        await login(viewer);
        await tap('Gia đình');
        await tap('Nhóm thử');
        expect(find.text('Mời thành viên'), findsOneWidget);
        expect(find.text('Hồ sơ chia sẻ'), findsNothing);
        await back();
        await logout();
        await login(owner);
        await tap('Hồ sơ chia sẻ');
        await tap('Quản lý');
        await tap('Cấp quyền');
        await tester.enterText(find.byType(TextFormField), viewer);
        await tap('Xem dữ liệu sức khỏe');
        await tap('Lưu');
        expect(find.text('• Xem dữ liệu sức khỏe'), findsOneWidget);
        await tap('Sửa quyền');
        expect(
          tester.widget<TextField>(find.byType(TextField)).readOnly,
          isTrue,
        );
        await tap('Nhận thông báo cảnh báo');
        await tap('Lưu');
        expect(find.text('• Xem dữ liệu sức khỏe'), findsOneWidget);
        expect(find.text('• Nhận thông báo cảnh báo'), findsOneWidget);
        await back();
        await logout();
        await login(viewer);
        await tap('Gia đình');
        await tap('Nhóm thử');
        await tap('Hồ sơ chia sẻ');
        expect(find.text('Lịch sử'), findsOneWidget);
        expect(find.text('Quản lý'), findsNothing);
        await back();
        await tap('Rời gia đình');
        await tap('Rời nhóm');
        expect(find.text('Bạn chưa tham gia gia đình nào.'), findsOneWidget);
        await tap('Hồ sơ sức khỏe');
        expect(find.text('Hồ sơ chia sẻ'), findsOneWidget);
        await logout();
        await login(owner);
        await tap('Hồ sơ chia sẻ');
        await tap('Quản lý');
        await tap('Thu hồi quyền');
        await tap('Thu hồi');
        expect(find.text('Đã thu hồi quyền'), findsOneWidget);
        await back();
        await logout();
        await login(viewer);
        expect(find.text('Hồ sơ chia sẻ'), findsNothing);
        expect(find.textContaining('Chưa có hồ sơ.'), findsOneWidget);
        await logout();
      } finally {
        if (api.token != null) {
          await tester.runAsync(() async {
            await session.logout();
          });
        }
        await tester.pumpWidget(const SizedBox.shrink());
        // Advance the test clock through Dart's WebSocket close timeout and
        // the pooled HTTP connection's idle timeout after the last response.
        session.dispose();
        await tester.pump(const Duration(seconds: 5));
        await tester.pump(const Duration(seconds: 15));
      }
    },
    timeout: const Timeout(Duration(minutes: 6)),
  );
}
