import 'dart:async';

import 'package:family_health/api.dart';
import 'package:family_health/main.dart';
import 'package:family_health/profile.dart';
import 'package:family_health/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'app_test.dart' show FakeApi;

class HistoryApi extends FakeApi {
  final requests = <Map<String, String>>[];
  final buckets = <String>[];
  bool revoked = false, invalid = false;
  Completer<Json>? pending;

  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    if (path.endsWith('/statistics')) {
      if (pending != null) return pending!.future;
      return {
        'observed_count': 1202,
        'valid_count': invalid ? 0 : 1200,
        'excluded_count': invalid ? 1202 : 2,
        'heart_rate_avg': 75,
        'spo2_avg': 97,
        'heart_rate_min': 68,
        'heart_rate_max': 82,
        'spo2_min': 96,
        'spo2_max': 98,
      };
    }
    if (path.endsWith('/statistics/buckets')) {
      final bucket = query!['bucket']!;
      buckets.add(bucket);
      final minutes = {'MINUTE': 1, 'FIFTEEN_MINUTES': 15, 'HOUR': 60}[bucket]!;
      final end = DateTime.parse(query['to']!);
      final count =
          end.difference(DateTime.parse(query['from']!)).inMinutes ~/ minutes;
      const pulse = [
        69,
        71,
        72,
        77,
        73,
        70,
        74,
        75,
        74,
        80,
        81,
        79,
        76,
        74,
        73,
        74,
      ];
      return {
        'items': [
          for (int i = 0; i < count; i++)
            if (i % 40 < 36)
              {
                'bucket_start': end
                    .subtract(Duration(minutes: (count - i) * minutes))
                    .toIso8601String(),
                'valid_count': invalid ? 0 : 12,
                'heart_rate_avg': invalid ? null : pulse[i % pulse.length],
                'spo2_avg': invalid ? null : 97 + (i % 9 - 4) / 5,
              },
        ],
      };
    }
    if (path.endsWith('/measurements')) {
      if (revoked) throw const ApiError(403, 'DENIED', 'Đã thu hồi quyền xem.');
      requests.add(query!);
      final first = !query.containsKey('beforeId');
      final instant = DateTime.parse(query['to']!)
          .subtract(const Duration(seconds: 5))
          .toIso8601String();
      return {
        'items': [
          {
            'measured_at': instant,
            'heart_rate': first ? 79 : 69,
            'spo2': 97,
            'contact_detected': !invalid,
            'quality': invalid ? 'INVALID' : 'VALID',
          },
        ],
        'has_more': first,
        'next_cursor': first
            ? {'beforeTime': instant, 'beforeId': 'b'}
            : null,
      };
    }
    return super.request(method, path, body: body, query: query);
  }
}

void main() {
  test(
    'Local dates include the last day and exclude the following midnight',
    () {
      final days = DateTimeRange(
        start: DateTime(2026, 1, 2),
        end: DateTime(2026, 1, 4),
      );
      final period = HistoryWindow.days(days, DateTime(2026, 1, 10));
      expect(period.from, DateTime(2026, 1, 2).toUtc());
      expect(period.to, DateTime(2026, 1, 5).toUtc());
      final now = DateTime(2026, 1, 4, 13, 15);
      expect(HistoryWindow.days(days, now).to, now.toUtc());
      expect(
        () => HistoryWindow.days(
          DateTimeRange(start: DateTime(2026, 1, 1), end: DateTime(2026, 2, 1)),
          DateTime(2026, 3),
        ),
        throwsA(isA<ApiError>()),
      );
    },
  );

  Future<HistoryApi> open(WidgetTester tester, {bool invalid = false}) async {
    final api = HistoryApi()..invalid = invalid;
    final session = AppSession(api);
    addTearDown(session.dispose);
    await session.signIn('test@example.test', 'test');
    await tester.pumpWidget(FamilyHealthApp(session: session));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Hồ sơ thử'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Lịch sử'));
    await tester.pumpAndSettle();
    return api;
  }

  Future<void> tap(WidgetTester tester, String label) async {
    if (label == 'Cũ hơn' || label == 'Mới hơn') {
      final context = tester.element(find.text(label));
      await Scrollable.of(
        context,
        axis: Axis.vertical,
      ).position.ensureVisible(context.findRenderObject()!);
      await tester.pumpAndSettle();
    }
    await tester.tap(find.text(label));
    await tester.pumpAndSettle();
  }

  testWidgets(
    'Full range averages stay visible while cursor pages preserve tied timestamps',
    (tester) async {
      final api = await open(tester);
      expect(find.text('1200 / 1202 mẫu hợp lệ'), findsOneWidget);
      expect(find.text('75.0 bpm'), findsOneWidget);
      expect(api.buckets, ['FIFTEEN_MINUTES']);
      final first = api.requests.single;
      await tap(tester, 'Cũ hơn');
      expect(api.requests.last, {
        ...first,
        'beforeTime': DateTime.parse(first['to']!)
            .subtract(const Duration(seconds: 5))
            .toIso8601String(),
        'beforeId': 'b',
      });
      expect(find.text('69.0 bpm • 97.0%'), findsOneWidget);
      expect(find.text('79.0 bpm • 97.0%'), findsNothing);
      await tap(tester, 'Mới hơn');
      expect(api.requests.last, first);
      expect(api.buckets, hasLength(1));
      await tap(tester, '7 ngày');
      expect(api.buckets.last, 'HOUR');
      expect(api.requests.last.containsKey('beforeId'), isFalse);
      expect(
        DateTime.parse(api.requests.last['to']!)
            .difference(DateTime.parse(api.requests.last['from']!)),
        const Duration(days: 7),
      );
      await tap(tester, '1 giờ');
      expect(api.buckets.last, 'MINUTE');
    },
  );

  testWidgets(
    'No valid samples retains contact details without chart or zero average',
    (tester) async {
      await open(tester, invalid: true);
      expect(
        find.text('Chưa có số đo hợp lệ trong khoảng này.'),
        findsOneWidget,
      );
      expect(find.textContaining('Không tiếp xúc'), findsOneWidget);
      expect(find.text('75.0 bpm'), findsNothing);
      expect(find.byType(ExpansionTile), findsNothing);
    },
  );

  testWidgets(
    'Revoked viewer loses the whole history on the next page request',
    (tester) async {
      final api = await open(tester);
      api.revoked = true;
      await tap(tester, 'Cũ hơn');
      expect(find.text('75.0 bpm'), findsNothing);
      expect(find.textContaining('mẫu hợp lệ'), findsNothing);
      expect(find.text('Đã thu hồi quyền xem.'), findsOneWidget);
    },
  );

  testWidgets(
    'Slow summary from an old range cannot replace a newer selection',
    (tester) async {
      final api = await open(tester);
      final pending = api.pending = Completer<Json>();
      await tester.tap(find.text('1 giờ'));
      await tester.pump();
      api.pending = null;
      await tester.tap(find.text('7 ngày'));
      await tester.pumpAndSettle();
      pending.complete({
        'observed_count': 0,
        'valid_count': 0,
        'excluded_count': 0,
      });
      await tester.pumpAndSettle();
      expect(find.text('1200 / 1202 mẫu hợp lệ'), findsOneWidget);
      expect(find.text('Trung bình theo từng giờ'), findsOneWidget);
    },
  );
}
