// Only tools/live_assistant_check.py supplies these isolated local accounts.
import 'dart:async';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:family_health/api.dart';
import 'package:family_health/chat.dart';
import 'package:family_health/knowledge.dart';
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
  _Api(String bearer)
    : super(
        Uri.parse('https://localhost:8443'),
        trustedCa: File('../output/local-ca.pem').readAsBytesSync(),
      ) {
    token = bearer;
  }
  String? document;
  Json? answer;
  final actions = <String>[];
  // Network I/O needs real timers. Carry errors across the Flutter test's
  // error-zone boundary as values and rethrow them in the caller's zone.
  Future<T> network<T>(Future<T> Function() operation) async {
    final outcome = await Zone.root.run(() async {
      try {
        final value = await operation();
        return () => value;
      } catch (error, stack) {
        return () => Error.throwWithStackTrace(error, stack);
      }
    });
    return outcome();
  }
  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    if (method != 'GET' && path.startsWith('/api/knowledge/')) {
      if (document == null ||
          !path.startsWith('/api/knowledge/documents/$document/')) {
        throw StateError('Not the document uploaded by this fixture');
      }
    }
    final value = await network(
      () => super.request(method, path, body: body, query: query),
    );
    if (method == 'POST' && path.endsWith('/messages')) answer = object(value);
    if (method != 'GET') actions.add('$method $path');
    return value;
  }

  @override
  Future<Json> uploadKnowledge(
    Map<String, String> fields,
    Uint8List bytes,
    String media,
  ) async {
    final uploaded = await network(
      () => super.uploadKnowledge(fields, bytes, media),
    );
    document = uploaded['document_id'] as String;
    return uploaded;
  }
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
    'Local AI with real HTTPS, reviewed source, hybrid statistics and revocation',
    (tester) async {
      final env = Platform.environment;
      final run = env['FH_AI_RUN']!;
      if (!RegExp(r'^[a-f0-9]{32}$').hasMatch(run))
        throw StateError('Use the local runner');
      final folder = '../.runtime/local-stack/assistant-$run';
      final data = File('$folder/fixture.txt').readAsBytesSync();
      final title = 'Tín hiệu mô phỏng ${run.substring(0, 8)}';
      final profile = env['FH_AI_PROFILE']!;
      final readerId = env['FH_AI_READER_ID']!;
      final admin = Zone.root.run(() => _Api(env['FH_AI_OWNER']!));
      final reader = Zone.root.run(() => _Api(env['FH_AI_READER']!));
      final manage = AppSession(admin), view = AppSession(reader);
      final key = GlobalKey();
      tester.view.physicalSize = const Size(1080, 980);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      Future<void> page(Widget child) async {
        await tester.pumpWidget(const SizedBox.shrink());
        await tester.pumpWidget(
          RepaintBoundary(
            key: key,
            child: MaterialApp(
              theme: ThemeData(
                fontFamily: 'Roboto',
                useMaterial3: true,
                colorScheme: ColorScheme.fromSeed(
                  seedColor: const Color(0xFF087F8C),
                ),
                scaffoldBackgroundColor: const Color(0xFFF5F8FA),
              ),
              debugShowCheckedModeBanner: false,
              home: child,
            ),
          ),
        );
      }

      Future<void> until(
        String label,
        bool Function() matches, {
        int seconds = 35,
      }) async {
        final deadline = DateTime.now().add(Duration(seconds: seconds));
        while (!matches()) {
          if (DateTime.now().isAfter(deadline)) fail('Timed out at $label');
          await tester.runAsync(
            () => Future<void>.delayed(const Duration(milliseconds: 200)),
          );
          await tester.pump(const Duration(milliseconds: 200));
        }
      }

      bool visible(Finder f) => f.evaluate().isNotEmpty;
      Future<void> tap(Finder f) async {
        await until('locating $f', () => visible(f));
        expect(f, findsOneWidget);
        await tester.ensureVisible(f);
        await tester.pump(const Duration(milliseconds: 400));
        await tester.tap(f);
        await tester.pump();
        await tester.pump(const Duration(milliseconds: 450));
      }

      Future<void> capture(String name) async {
        await tester.pump(const Duration(milliseconds: 500));
        await tester.runAsync(() async {
          final boundary =
              key.currentContext!.findRenderObject()! as RenderRepaintBoundary;
          final image = await boundary.toImage();
          try {
            final bytes = await image.toByteData(
              format: ui.ImageByteFormat.png,
            );
            await File('$folder/$name.png')
                .writeAsBytes(bytes!.buffer.asUint8List());
          } finally {
            image.dispose();
          }
        });
      }

      Future<void> confirm(String label) async {
        await tap(
          find.descendant(
            of: find.byType(AlertDialog),
            matching: find.widgetWithText(FilledButton, label),
          ),
        );
      }

      final doc = find.ancestor(
        of: find.text(title),
        matching: find.byType(Card),
      );
      Finder docAction(String text) =>
          find.descendant(of: doc, matching: find.text(text));
      Future<void> action(String label) async {
        await tap(docAction(label));
        await confirm(label);
        await until(
          'completion of $label',
          () =>
              !visible(docAction(label)) &&
              !visible(find.byType(LinearProgressIndicator)),
        );
      }

      Future<void> openChat() async {
        await page(Scaffold(body: AssistantPage(session: view)));
        await tap(find.text('Hội thoại mới'));
        await until(
          'new conversation',
          () => visible(find.textContaining('Bắt đầu bằng câu hỏi về số liệu')),
        );
      }

      Future<void> ask(String text, {required bool health}) async {
        reader.answer = null;
        await tester.enterText(
          find.widgetWithText(TextField, 'Câu hỏi của bạn'),
          text,
        );
        await tap(find.widgetWithText(FilledButton, 'Gửi'));
        await until(
          'model answer',
          () => visible(find.text('Gửi')),
          seconds: 155,
        );
        final answer = reader.answer;
        if (answer == null || answer['status'] != 'COMPLETED')
          fail(
            'No completed answer for health=$health, status=${answer?['status']}',
          );
        final citations = objects(answer['citations']);
        expect(citations, isNotEmpty);
        expect(
          citations.every((c) => c['document_id'] == admin.document),
          isTrue,
        );
        expect(find.text(answer['content'] as String), findsOneWidget);
        if (health) {
          expect(find.textContaining('4/7 mẫu hợp lệ.'), findsOneWidget);
          expect(
            find.textContaining(
              'Nhịp tim trung bình 85 bpm; SpO₂ trung bình 97.5%.',
            ),
            findsOneWidget,
          );
        } else {
          expect(answer['content'], contains('[1]'));
          expect(find.textContaining('4/7 mẫu hợp lệ.'), findsNothing);
        }
        expect(find.textContaining('[1] $title'), findsOneWidget);
      }

      Future<void> eraseChat() async {
        await tap(find.byTooltip('Xóa hội thoại'));
        await confirm('Xóa');
        await until(
          'delete conversation',
          () => visible(find.textContaining('Chưa có hội thoại.')),
        );
      }

      try {
        await page(
          KnowledgePage(
            session: manage,
            chooseFile: () async =>
                PickedKnowledge('fixture.txt', 'text/plain', data),
          ),
        );
        await tap(find.text('Tải tài liệu'));
        for (final pair in [
          ('Tên tài liệu', title),
          ('Nhà xuất bản', 'Smart Family Health'),
          ('Phiên bản', 'TEST-1'),
        ]) {
          await tester.enterText(
            find.widgetWithText(TextFormField, pair.$1),
            pair.$2,
          );
        }
        await tap(find.text('Chọn PDF hoặc TXT'));
        await tap(find.text('Tải lên'));
        await tap(docAction('Xem tài liệu'));
        await until(
          'check source',
          () => visible(
            find.textContaining(
              'Tài liệu kiểm thử kỹ thuật Smart Family Health',
            ),
          ),
        );
        await tester.pageBack();
        await tester.pumpAndSettle();
        await action('Duyệt');
        expect(docAction('Công bố'), findsNothing);
        await action('Lập chỉ mục');
        await until(
          'embedding',
          () => visible(docAction('Công bố')),
          seconds: 180,
        );
        final path = '/api/knowledge/documents/${admin.document}';
        await tester.runAsync(() async {
          await expectLater(
            reader.request('GET', '$path/preview'),
            throwsA(isA<ApiError>().having((e) => e.status, 'status', 403)),
          );
        });
        await action('Công bố');
        await until('publication', () => visible(docAction('Ngừng công bố')));
        stdout.writeln(
          'PASS Flutter review, index, unpublished denial and publication',
        );

        await openChat();
        await tap(find.byType(ExpansionTile));
        await tap(find.widgetWithText(CheckboxListTile, 'Hồ sơ AI mô phỏng'));
        await tap(find.byType(ExpansionTile));
        expect(find.text('Đang hỏi về Hồ sơ AI mô phỏng'), findsOneWidget);
        await ask(env['FH_AI_QUESTION']!, health: true);
        await capture('hybrid');
        await tap(find.byTooltip('Lưu trữ hội thoại'));
        await until(
          'archive',
          () => visible(find.text('Hội thoại đã lưu trữ')),
        );
        expect(
          tester.widget<TextField>(find.byType(TextField)).enabled,
          isFalse,
        );
        await tester.pageBack();
        await tester.pump(const Duration(milliseconds: 500));
        await tap(find.textContaining('Đã lưu trữ'));
        await until(
          'history',
          () => visible(find.textContaining('4/7 mẫu hợp lệ.')),
        );
        await tap(find.byTooltip('Mở lại hội thoại'));
        await until(
          'reopen',
          () => visible(find.byTooltip('Lưu trữ hội thoại')),
        );
        await tester.runAsync(() async {
          await admin.request(
            'DELETE',
            '/api/profiles/$profile/grants/$readerId',
          );
        });
        await until(
          'redaction after revoke',
          () => visible(
            find.textContaining('không còn quyền xem hồ sơ liên quan'),
          ),
        );
        expect(find.textContaining('4/7 mẫu hợp lệ.'), findsNothing);
        expect(find.textContaining('[1] $title'), findsNothing);
        await eraseChat();
        stdout.writeln(
          'PASS hybrid, archive, reopen, revoked grant and deletion',
        );

        await openChat();
        await ask(
          'Khi cảm biến không có tiếp xúc, ứng dụng nên hiển thị số đo trực tiếp như thế nào?',
          health: false,
        );
        await capture('knowledge');
        await tap(find.textContaining('[1] $title'));
        await until(
          'citation preview',
          () => visible(
            find.textContaining(
              'Tài liệu kiểm thử kỹ thuật Smart Family Health',
            ),
          ),
        );
        await capture('source');
        await tester.runAsync(() async {
          await admin.request(
            'PUT',
            '$path/publication',
            body: {'effective': false},
          );
        });
        await until('source withdrawn', () => visible(find.text('Thử lại')));
        expect(
          find.textContaining('Tài liệu kiểm thử kỹ thuật Smart Family Health'),
          findsNothing,
        );
        await tester.pageBack();
        await tester.pump(const Duration(milliseconds: 500));
        await until(
          'answer withdrawn',
          () => visible(
            find.textContaining('nguồn kiến thức liên quan không còn hiệu lực'),
          ),
        );
        expect(find.textContaining('[1] $title'), findsNothing);
        await eraseChat();
        expect(
          reader.actions.where((s) => s.startsWith('DELETE ')),
          hasLength(2),
        );
        stdout.writeln(
          'PASS knowledge, source, withdrawal, history and deletion',
        );
      } finally {
        await tester.pumpWidget(const SizedBox.shrink());
        manage.dispose();
        view.dispose();
        await tester.pump(const Duration(seconds: 5));
        await tester.pump(const Duration(seconds: 15));
      }
    },
    timeout: const Timeout(Duration(minutes: 11)),
  );
}
