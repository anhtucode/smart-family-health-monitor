import 'dart:async';

import 'package:family_health/api.dart';
import 'package:family_health/profile.dart';
import 'package:family_health/session.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'app_test.dart' show FakeApi;

class RawApi extends FakeApi {
  final pages = <Map<String, String>>[];
  final samples = <String>[];
  Completer<Json>? pending;
  bool revoked = false, bad = false, empty = false;
  Json response(String id) => {
    'chunk_id': id,
    'checksum': bad ? 'different' : 'digest-$id',
    'samples': [
      {'red': 100, 'ir': 110},
      {'red': 104, 'ir': 120},
    ],
  };

  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    if (path.endsWith('/measurements/latest')) {
      return {
        'monitoring': {
          'session': {'session_id': 's'},
        },
      };
    }
    if (revoked)
      throw const ApiError(403, 'FORBIDDEN', 'Bạn không còn quyền xem hồ sơ.');
    if (path.endsWith('/ppg/page')) {
      pages.add(query!);
      if (empty) return {'recording_count': 0, 'chunks': []};
      final second = query['recordingId'] == 'r2';
      final tail = query['afterSequence'] == '1';
      return {
        'recording_id': second ? 'r2' : 'r1',
        'session_id': 's',
        'recording_number': second ? 2 : 1,
        'recording_count': 2,
        'previous_recording_id': second ? 'r1' : null,
        'next_recording_id': second ? null : 'r2',
        'sample_rate_hz': 100,
        'total_sample_count': second ? 2 : 6,
        'start_time': '2026-01-02T09:05:00Z',
        'chunk_count': second ? 1 : 4,
        'has_previous': tail,
        'has_next': !tail && !second,
        'completeness': second ? 'UNVERIFIED' : 'MISSING_CHUNKS',
        'unavailable_chunks': 1,
        'chunks': [
          for (final i
              in second
                  ? [0]
                  : tail
                  ? [2, 3]
                  : [0, 1])
            {
              'chunk_id': 'c$i',
              'chunk_sequence': i,
              'sample_count': i == 1 ? null : 2,
              'storage_state': i == 1 ? 'MISSING' : 'STORED',
              'checksum': 'digest-c$i',
            },
        ],
      };
    }
    if (path.endsWith('/samples')) {
      final id = path.split('/').reversed.elementAt(1);
      samples.add(id);
      if (pending != null) return pending!.future;
      return response(id);
    }
    return super.request(method, path, body: body, query: query);
  }
}

void main() {
  Future<RawApi> open(WidgetTester tester, {bool empty = false}) async {
    final api = RawApi()
      ..token = 'test'
      ..empty = empty;
    final session = AppSession(api);
    addTearDown(session.dispose);
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: RawPage(session: session, profile: 'p'),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(api.pages.single, {'sessionId': 's', 'limit': '25'});
    if (!empty) {
      await tester.tap(find.textContaining('mẫu đã lưu'));
      await tester.pumpAndSettle();
    }
    return api;
  }

  Future<void> press(WidgetTester tester, String label) async {
    await tester.tap(find.byTooltip(label));
    await tester.pumpAndSettle();
  }

  testWidgets(
    'Only stored chunks open and both cursors keep the original session',
    (tester) async {
      tester.view.physicalSize = const Size(360, 700);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final api = await open(tester);
      await tester.tap(find.text('Thiếu dữ liệu'));
      expect(api.samples, isEmpty);
      await press(tester, 'Trang khối sau');
      expect(api.pages.last, {
        'sessionId': 's',
        'limit': '25',
        'recordingId': 'r1',
        'afterSequence': '1',
      });
      expect(find.text('Khối 2–3 • 4 khối'), findsOneWidget);
      expect(find.textContaining('1 khối chưa có dữ liệu'), findsOneWidget);
      await tester.tap(find.text('Đã lưu').first);
      await tester.pumpAndSettle();
      expect(api.samples, ['c2']);
      expect(find.text('Tín hiệu khối 2'), findsOneWidget);
      await press(tester, 'Trang khối trước');
      expect(api.pages.last, {
        'sessionId': 's',
        'limit': '25',
        'recordingId': 'r1',
        'beforeSequence': '2',
      });
      expect(find.byType(SignalChart), findsNothing);
      await press(tester, 'Bản ghi sau');
      expect(api.pages.last, {
        'sessionId': 's',
        'limit': '25',
        'recordingId': 'r2',
      });
      expect(find.textContaining('Chưa nhận bản tin kết thúc'), findsOneWidget);
      await press(tester, 'Bản ghi trước');
      expect(api.pages.last['recordingId'], 'r1');
      expect(tester.takeException(), isNull);
    },
  );
  testWidgets('Old samples arriving after a page change are ignored', (
    tester,
  ) async {
    final api = await open(tester);
    api.pending = Completer<Json>();
    await tester.tap(find.text('Đã lưu'));
    await tester.pump();
    await press(tester, 'Trang khối sau');
    api.pending!.complete(api.response('c0'));
    await tester.pumpAndSettle();
    expect(find.byType(SignalChart), findsNothing);
    expect(find.text('Khối 2–3 • 4 khối'), findsOneWidget);
  });
  testWidgets('A mismatched response never produces a chart', (tester) async {
    final api = await open(tester);
    api.bad = true;
    await tester.tap(find.text('Đã lưu'));
    await tester.pumpAndSettle();
    expect(find.byType(SignalChart), findsNothing);
    expect(find.textContaining('không khớp'), findsOneWidget);
  });
  testWidgets('Permission loss while reading removes all recording data', (
    tester,
  ) async {
    final api = await open(tester);
    api.revoked = true;
    await tester.tap(find.text('Đã lưu'));
    await tester.pumpAndSettle();
    expect(find.textContaining('mẫu đã lưu'), findsNothing);
    expect(find.byType(SignalChart), findsNothing);
    expect(find.text('Thử lại'), findsOneWidget);
  });
  testWidgets('No recording is distinct from missing samples', (tester) async {
    await open(tester, empty: true);
    expect(find.textContaining('chưa có tín hiệu PPG'), findsOneWidget);
    expect(find.byType(SignalChart), findsNothing);
  });
}
