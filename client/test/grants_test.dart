import 'package:family_health/api.dart';
import 'package:family_health/management.dart';
import 'package:family_health/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'app_test.dart' show FakeApi;

class GrantApi extends FakeApi {
  final updates = <Json>[];
  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    if (path.endsWith('/grants')) {
      if (method == 'PUT') {
        updates.add(object(body));
        return {};
      }
      return [
        {
          'email': 'viewer@example.test',
          'display_name': 'Nguyễn Minh An',
          'status': 'ACTIVE',
          'viewer_user_id': 'viewer',
          'can_view_health': true,
          'can_receive_alert': true,
          'can_manage_profile': false,
          'can_manage_alert': false,
          'can_manage_device': true,
        },
        {
          'email': 'former@example.test',
          'display_name': 'Trần Thanh Hà',
          'status': 'REVOKED',
          'viewer_user_id': 'former',
          'can_manage_alert': true,
        },
      ];
    }
    return super.request(method, path, body: body, query: query);
  }
}

Widget managementFixture(AppSession session) => ManagementPage(
  session: session,
  profile: FakeApi.profile,
  name: 'Hồ sơ thử',
  rights: const {'is_manager': true, 'MANAGE_PROFILE': true},
);

void main() {
  Future<GrantApi> open(WidgetTester tester) async {
    final api = GrantApi();
    final session = AppSession(api);
    addTearDown(session.dispose);
    await tester.pumpWidget(
      MaterialApp(home: Scaffold(body: managementFixture(session))),
    );
    await tester.pumpAndSettle();
    return api;
  }

  Future<void> tap(WidgetTester tester, String text) async {
    final item = find.text(text);
    await tester.ensureVisible(item);
    await tester.pumpAndSettle();
    await tester.tap(item);
    await tester.pumpAndSettle();
  }

  testWidgets(
    'Editing a grant changes only the requested rights and locks its email',
    (tester) async {
      final api = await open(tester);
      expect(find.text('Sửa quyền'), findsOneWidget);
      expect(find.text('• Quản lý quy tắc cảnh báo'), findsNothing);
      await tap(tester, 'Sửa quyền');
      expect(tester.widget<TextField>(find.byType(TextField)).readOnly, isTrue);
      await tap(tester, 'Nhận thông báo cảnh báo');
      await tap(tester, 'Chỉnh sửa thông tin hồ sơ');
      await tap(tester, 'Lưu');
      expect(api.updates.single, {
        'viewerEmail': 'viewer@example.test',
        'canViewHealth': true,
        'canReceiveAlert': false,
        'canManageProfile': true,
        'canManageAlert': false,
        'canManageDevice': true,
      });
    },
  );
  testWidgets(
    'New grant form prevents accidental replacement of current rights',
    (tester) async {
      final api = await open(tester);
      await tap(tester, 'Cấp quyền');
      await tester.enterText(
        find.byType(TextFormField),
        ' Viewer@Example.test ',
      );
      await tap(tester, 'Xem dữ liệu sức khỏe');
      await tap(tester, 'Lưu');
      expect(find.textContaining('Người này đã có quyền'), findsOneWidget);
      expect(api.updates, isEmpty);
    },
  );
  testWidgets('Editing a grant cannot silently revoke all rights', (
    tester,
  ) async {
    final api = await open(tester);
    await tap(tester, 'Sửa quyền');
    for (final label in [
      'Xem dữ liệu sức khỏe',
      'Nhận thông báo cảnh báo',
      'Quản lý thiết bị/giám sát',
    ]) {
      await tap(tester, label);
    }
    await tap(tester, 'Lưu');
    expect(find.textContaining('Để bỏ tất cả quyền'), findsOneWidget);
    expect(api.updates, isEmpty);
  });
}
