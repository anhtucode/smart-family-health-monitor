import 'package:family_health/profile.dart';
import 'package:family_health/screens.dart';
import 'package:family_health/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'app_test.dart' show FakeApi;

class EventApi extends FakeApi {
  final pages = <Map<String, String>>[];
  bool acknowledged = false;
  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    if (path == '/api/notifications/older/acknowledge') {
      acknowledged = true;
      return {};
    }
    if (path.endsWith('/alerts') || path == '/api/notifications') {
      pages.add(query!);
      final older = query.containsKey('beforeId');
      final id = older ? 'older' : 'newest';
      return {
        'items': [
          {
            'notification_id': id,
            'alert_id': id,
            'event_type': older ? 'OFFLINE' : 'NO_CONTACT',
            'lifecycle_state': 'ACTIVE',
            if (older && acknowledged) ...{
              'read_at': 'now',
              'acknowledged_at': 'now',
            },
          },
        ],
        'has_more': !older,
        if (!older)
          'next_cursor': {
            'beforeTime': '2026-12-01T03:04:05.123456Z',
            'beforeId': 'newest',
          },
      };
    }
    return super.request(method, path, body: body, query: query);
  }
}

void main() {
  for (final alerts in [true, false]) {
    testWidgets(
      alerts ? 'Alert pages reset the cursor on filter and profile changes' : 'Acknowledgement keeps the current notification page and unread resets it',
      (tester) async {
        final api = EventApi();
        final session = AppSession(api);
        addTearDown(session.dispose);
        Widget view(String id) => MaterialApp(
          home: Scaffold(
            body: alerts
                ? ProfileAlerts(session: session, profile: id)
                : NotificationsPage(session: session),
          ),
        );
        await tester.pumpWidget(view('one'));
        await tester.pumpAndSettle();
        Future<void> tap(String label) async {
          await tester.tap(find.text(label));
          await tester.pumpAndSettle();
        }

        expect(find.text('Thiết bị mất tiếp xúc'), findsOneWidget);
        await tap('Cũ hơn');
        expect(api.pages.last['beforeId'], 'newest');
        expect(api.pages.last['beforeTime'], '2026-12-01T03:04:05.123456Z');
        expect(find.text('Thiết bị mất kết nối'), findsOneWidget);
        await tap('Mới hơn');
        expect(api.pages.last, api.pages.first);
        await tap('Cũ hơn');
        if (alerts) {
          expect(api.pages.last['state'], 'ACTIVE');
          await tap('Chỉ cảnh báo đang mở');
          expect(api.pages.last.containsKey('state'), isFalse);
          expect(api.pages.last.containsKey('beforeId'), isFalse);
          await tap('Cũ hơn');
          await tester.pumpWidget(view('two'));
          await tester.pumpAndSettle();
        } else {
          await tester.tap(find.byTooltip('Thao tác thông báo'));
          await tester.pumpAndSettle();
          await tap('Xác nhận đã xem');
          expect(find.textContaining('Đã xác nhận'), findsOneWidget);
          expect(find.byTooltip('Thao tác thông báo'), findsNothing);
          expect(api.pages.last['beforeId'], 'newest');
          await tap('Chỉ chưa đọc');
          expect(api.pages.last['unreadOnly'], 'true');
        }
        expect(api.pages.last.containsKey('beforeId'), isFalse);
        expect(find.text('Thiết bị mất tiếp xúc'), findsOneWidget);
      },
    );
  }
}
