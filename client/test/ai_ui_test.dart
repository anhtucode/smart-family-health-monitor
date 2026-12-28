import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:family_health/api.dart';
import 'package:family_health/chat.dart';
import 'package:family_health/knowledge.dart';
import 'package:family_health/main.dart';
import 'package:family_health/session.dart';

import 'app_test.dart' show FakeApi;

class AiUiApi extends FakeApi {
  static const conversation = '20000000-0000-0000-0000-000000000001';
  static const document = '30000000-0000-0000-0000-000000000001';
  static const chunk = '40000000-0000-0000-0000-000000000001';
  static const answer =
      'Dữ liệu mô phỏng: nhịp tim trung bình 82 bpm. PPG cần tiếp xúc ổn định [1].';
  bool admin = false,
      expired = false,
      denySend = false,
      unavailable = false,
      withdrawn = false,
      deleted = false,
      archived = false,
      older = false;
  bool indexDone = false;
  String approval = 'PENDING', indexState = 'NOT_INDEXED';
  bool published = false;
  Json? sent;
  Map<String, String>? uploaded;
  final operations = <String>[];
  final queries = <String, Map<String, String>?>{};
  Completer<dynamic>? historyWait;
  Completer<dynamic>? sendWait;
  List<Json>? profileList;
  List<Json> get messages => [
    {
      'message_id': 'user',
      'role': 'USER',
      'content': 'Giải thích dữ liệu mô phỏng',
      'status': 'COMPLETED',
      'created_at': '2026-12-01T09:00:00Z',
    },
    {
      'message_id': 'assistant',
      'role': 'ASSISTANT',
      'content': withdrawn
          ? 'Nguồn đã ngừng hiệu lực. Nội dung được ẩn.'
          : answer,
      'status': withdrawn ? 'SOURCE_WITHDRAWN' : 'COMPLETED',
      'created_at': '2026-12-01T09:00:01Z',
      'citations': withdrawn
          ? []
          : [
              {
                'chunk_id': chunk,
                'document_id': document,
                'title': 'Quy trình đo PPG (mô phỏng)',
                'publisher': 'Nguồn tổng hợp kiểm thử',
                'version': '1.0',
                'citation_order': 0,
                'source_page': null,
              },
            ],
    },
  ];
  Json get doc => {
    'document_id': document,
    'title': 'Tài liệu thử',
    'publisher': 'Nhà xuất bản thử',
    'version': '1.0',
    'approval_state': approval,
    'index_state': indexDone ? 'INDEXED' : indexState,
    'effective': published,
  };

  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    operations.add('$method $path');
    if (path == '/api/profiles' && profileList != null) return profileList!;
    queries[path] = query;
    if (path == '/api/auth/login') {
      final result = object(
        await super.request(method, path, body: body, query: query),
      );
      result['user'] = {...object(result['user']), 'knowledge_admin': admin};
      return result;
    }
    if (expired) throw const ApiError(401, 'UNAUTHORIZED', 'Phiên hết hạn.');
    if (path == '/api/auth/me')
      return {
        'user_id': 'test-user',
        'display_name': 'Người thử',
        'email': 'test@example.test',
        'knowledge_admin': admin,
      };
    if (path == '/api/ai/conversations' && method == 'GET')
      return {
        'items': deleted
            ? []
            : [
                {
                  'conversation_id': conversation,
                  'title': 'Hội thoại thử',
                  'archived': archived,
                  'created_at': '2026-12-01T09:00:00Z',
                },
              ],
        'has_more': false,
      };
    if (path == '/api/ai/conversations' && method == 'POST')
      return {
        'conversation_id': conversation,
        'title': 'Hội thoại',
        'archived': false,
      };
    if (path.endsWith('/messages') && method == 'GET') {
      if (historyWait != null) return historyWait!.future;
      return {
        'items': unavailable ? [] : messages,
        'has_more': older && query?['beforeId'] == null,
        'next_cursor': {
          'beforeTime': '2026-12-01T00:00:00Z',
          'beforeId': conversation,
        },
      };
    }
    if (path.endsWith('/messages') && method == 'POST') {
      sent = object(body);
      if (sendWait != null) return sendWait!.future;
      if (denySend)
        throw const ApiError(
          403,
          'FORBIDDEN',
          'Quyền xem hồ sơ đã bị thu hồi.',
        );
      if (unavailable)
        throw const ApiError(
          503,
          'AI_UNAVAILABLE',
          'AI chưa sẵn sàng. Không tạo số đo thay thế.',
        );
      return messages.last;
    }
    if (path == '/api/ai/conversations/$conversation' && method == 'PATCH') {
      archived = object(body)['archived'] == true;
      return null;
    }
    if (path == '/api/ai/conversations/$conversation' && method == 'DELETE') {
      deleted = true;
      return null;
    }
    if (path == '/api/knowledge/documents') {
      if (!admin)
        throw const ApiError(
          403,
          'FORBIDDEN',
          'Quyền quản trị tài liệu đã bị thu hồi.',
        );
      return {
        'items': [doc],
        'has_more': false,
      };
    }
    if (path.endsWith('/review')) {
      approval = '${object(body)['decision']}';
      return doc;
    }
    if (path.endsWith('/index')) {
      indexState = 'INDEXING';
      return {'index_state': indexState};
    }
    if (path.endsWith('/publication')) {
      published = object(body)['effective'] == true;
      return doc;
    }
    if (path.endsWith('/preview')) {
      if (withdrawn)
        throw const ApiError(403, 'FORBIDDEN', 'Tài liệu đã ngừng công bố.');
      return {
        'media_type': 'text/plain',
        'text': 'Nội dung nguồn mô phỏng. Tiếp xúc cảm biến ổn định giúp thu nhận PPG.',
      };
    }
    return super.request(method, path, body: body, query: query);
  }

  @override
  Future<Json> uploadKnowledge(
    Map<String, String> fields,
    Uint8List bytes,
    String media,
  ) async {
    if (!admin)
      throw const ApiError(403, 'FORBIDDEN', 'Quyền quản trị đã bị thu hồi.');
    uploaded = fields;
    expect(media, 'text/plain');
    expect(utf8.decode(bytes), 'Dữ liệu tài liệu mô phỏng.');
    return doc;
  }
}

Future<(AiUiApi, AppSession)> bootAi(
  WidgetTester tester, {
  AiUiApi? api,
  bool conversation = true,
}) async {
  final backend = api ?? AiUiApi();
  final session = AppSession(backend);
  addTearDown(() async {
    await tester.pumpWidget(const SizedBox.shrink());
    session.dispose();
  });
  await session.signIn('test@example.test', 'synthetic');
  await tester.pumpWidget(FamilyHealthApp(session: session));
  await tester.pumpAndSettle();
  await tester.tap(find.widgetWithText(NavigationDestination, 'Trợ lý AI'));
  await tester.pumpAndSettle();
  if (conversation) {
    await tester.tap(find.text('Hội thoại thử'));
    await tester.pumpAndSettle();
  }
  return (backend, session);
}

Future<void> confirm(WidgetTester tester, String label) async {
  await tester.tap(
    find.descendant(
      of: find.byType(AlertDialog),
      matching: find.widgetWithText(FilledButton, label),
    ),
  );
  await tester.pumpAndSettle();
}

class PdfUiApi extends AiUiApi {
  final pages = <int>[];
  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    if (path.endsWith('/preview')) {
      if (withdrawn)
        throw const ApiError(403, 'FORBIDDEN', 'Tài liệu đã ngừng công bố.');
      return {'media_type': 'application/pdf', 'page_count': 2};
    }
    return super.request(method, path, body: body, query: query);
  }

  @override
  Future<Uint8List> previewPage(String document, int page) async {
    pages.add(page);
    return base64Decode(
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC',
    );
  }
}

void main() {
  testWidgets('A completed send cannot restore chat while the app is hidden', (
    tester,
  ) async {
    final (api, _) = await bootAi(tester);
    api.sendWait = Completer<dynamic>();
    await tester.tap(find.byType(ExpansionTile));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(CheckboxListTile, 'Hồ sơ thử'));
    await tester.pumpAndSettle();
    expect(find.text('Đang hỏi về Hồ sơ thử'), findsOneWidget);
    await tester.enterText(
      find.widgetWithText(TextField, 'Câu hỏi của bạn'),
      'Kiểm tra',
    );
    await tester.tap(find.widgetWithText(FilledButton, 'Gửi'));
    await tester.pump();
    expect(api.sent?['profileIds'], [FakeApi.profile]);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    await tester.pump();
    final before = api.operations.length;
    api.sendWait!.complete(api.messages.last);
    await tester.pump();
    await tester.pump(const Duration(seconds: 6));
    expect(api.operations.length, before);
    expect(find.text(AiUiApi.answer), findsNothing);
    expect(find.textContaining('Hồ sơ thử'), findsNothing);
    api.profileList = [];
    api.historyWait = Completer<dynamic>();
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
    await tester.pump();
    expect(find.text(AiUiApi.answer), findsNothing);
    expect(find.textContaining('Hồ sơ thử'), findsNothing);
    api.historyWait!.complete({'items': [], 'has_more': false});
    await tester.pumpAndSettle();
    expect(find.textContaining('Chưa chọn hồ sơ'), findsOneWidget);
  });
  testWidgets(
    'Long profile lists scroll without pushing the question off screen',
    (tester) async {
      final api = AiUiApi();
      await bootAi(tester, api: api);
      api.profileList = [
        for (var i = 0; i < 15; i++)
          {'profile_id': 'p$i', 'full_name': 'Người $i'},
      ];
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      await tester.tap(find.byType(ExpansionTile));
      await tester.pumpAndSettle();
      final list = find.descendant(
        of: find.byType(ExpansionTile),
        matching: find.byType(ListView),
      );
      await tester.drag(list, const Offset(0, -1000));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(CheckboxListTile, 'Người 14'));
      await tester.pumpAndSettle();
      expect(find.text('Đang hỏi về Người 14'), findsOneWidget);
      expect(find.text('Gửi').hitTestable(), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );
  testWidgets(
    'PDF source opens the cited page, navigates, and clears the image on withdrawal',
    (tester) async {
      final api = PdfUiApi();
      final session = AppSession(api);
      addTearDown(() async {
        await tester.pumpWidget(const SizedBox.shrink());
        session.dispose();
      });
      await session.signIn('test@example.test', 'synthetic');
      await tester.pumpWidget(
        MaterialApp(
          home: SourceScreen(
            session: session,
            document: AiUiApi.document,
            title: 'PDF kiểm thử',
            initialPage: 2,
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Trang 2 / 2'), findsOneWidget);
      expect(find.byType(Image), findsOneWidget);
      expect(api.pages, [2]);
      await tester.tap(find.byTooltip('Trang PDF trước'));
      await tester.pumpAndSettle();
      expect(find.text('Trang 1 / 2'), findsOneWidget);
      expect(api.pages, [2, 1]);
      api.withdrawn = true;
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      expect(find.byType(Image), findsNothing);
      expect(find.text('Tài liệu đã ngừng công bố.'), findsOneWidget);
    },
  );
  testWidgets(
    'A late background refresh cannot restore hidden chat content on resume',
    (tester) async {
      final (api, _) = await bootAi(tester);
      final snapshot = api.messages;
      final pending = Completer<dynamic>();
      api.historyWait = pending;
      await tester.pump(const Duration(seconds: 5));
      await tester.pump();
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
      pending.complete({'items': snapshot, 'has_more': false});
      await tester.pump();
      final resumed = Completer<dynamic>();
      api.historyWait = resumed;
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
      tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
      await tester.pump();
      expect(find.text(AiUiApi.answer), findsNothing);
      resumed.complete({'items': [], 'has_more': false});
      await tester.pumpAndSettle();
    },
  );
  testWidgets(
    'AI submits explicit selected profiles and opens a real source view',
    (tester) async {
      final (api, _) = await bootAi(tester);
      await tester.tap(find.byType(ExpansionTile));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(CheckboxListTile, 'Hồ sơ thử'));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.widgetWithText(TextField, 'Câu hỏi của bạn'),
        'Thống kê hồ sơ đã chọn.',
      );
      await tester.tap(find.widgetWithText(FilledButton, 'Gửi'));
      await tester.pumpAndSettle();
      expect(api.sent?['profileIds'], [FakeApi.profile]);
      expect(api.sent?['question'], 'Thống kê hồ sơ đã chọn.');
      expect(find.text(AiUiApi.answer), findsOneWidget);
      await tester.tap(find.textContaining('[1] Quy trình đo PPG'));
      await tester.pumpAndSettle();
      expect(find.byType(SourceScreen), findsOneWidget);
      expect(find.textContaining('Nội dung nguồn mô phỏng.'), findsOneWidget);
    },
  );
  testWidgets(
    'Withdrawal refreshes the visible older history page and clears its citations',
    (tester) async {
      final api = AiUiApi()..older = true;
      await bootAi(tester, api: api);
      await tester.tap(find.text('Tin nhắn cũ hơn'));
      await tester.pumpAndSettle();
      expect(
        api.queries['/api/ai/conversations/${AiUiApi.conversation}/messages']?['beforeId'],
        AiUiApi.conversation,
      );
      api.withdrawn = true;
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      expect(find.text(AiUiApi.answer), findsNothing);
      expect(find.textContaining('[1] Quy trình đo PPG'), findsNothing);
      expect(
        find.text('Nguồn đã ngừng hiệu lực. Nội dung được ẩn.'),
        findsOneWidget,
      );
    },
  );
  testWidgets('A source already open is cleared on withdrawal', (tester) async {
    final (api, _) = await bootAi(tester);
    await tester.tap(find.textContaining('[1] Quy trình đo PPG'));
    await tester.pumpAndSettle();
    api.withdrawn = true;
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.textContaining('Nội dung nguồn mô phỏng.'), findsNothing);
    expect(find.text('Tài liệu đã ngừng công bố.'), findsOneWidget);
  });
  testWidgets(
    'Revoked health permission removes chat data and protected routes',
    (tester) async {
      final (api, session) = await bootAi(tester);
      api.denySend = true;
      await tester.enterText(
        find.widgetWithText(TextField, 'Câu hỏi của bạn'),
        'Xem hồ sơ',
      );
      await tester.tap(find.widgetWithText(FilledButton, 'Gửi'));
      await tester.pumpAndSettle();
      expect(find.text(AiUiApi.answer), findsNothing);
      expect(find.byType(ConversationScreen), findsNothing);
      expect(session.authenticated, isTrue);
    },
  );
  testWidgets(
    'Expired session while reading chat clears both messages and navigation',
    (tester) async {
      final (api, session) = await bootAi(tester);
      api.expired = true;
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      expect(find.text(AiUiApi.answer), findsNothing);
      expect(find.widgetWithText(FilledButton, 'Đăng nhập'), findsOneWidget);
      expect(session.api.token, isNull);
    },
  );
  testWidgets('Chat visibility expires if permission refresh hangs', (
    tester,
  ) async {
    final (api, _) = await bootAi(tester);
    final pending = Completer<dynamic>();
    api.historyWait = pending;
    await tester.pump(const Duration(seconds: 5));
    await tester.pump();
    await tester.pump(const Duration(seconds: 8));
    await tester.pump();
    expect(find.text(AiUiApi.answer), findsNothing);
    expect(find.textContaining('Nội dung đã được ẩn.'), findsOneWidget);
    pending.complete({'items': [], 'has_more': false});
    await tester.pumpAndSettle();
  });
  testWidgets(
    'Archive disables sending, reopening restores it, and delete returns to the list',
    (tester) async {
      final (api, _) = await bootAi(tester);
      await tester.tap(find.byTooltip('Lưu trữ hội thoại'));
      await tester.pumpAndSettle();
      expect(
        tester
            .widget<FilledButton>(find.widgetWithText(FilledButton, 'Gửi'))
            .onPressed,
        isNull,
      );
      await tester.tap(find.byTooltip('Mở lại hội thoại'));
      await tester.pumpAndSettle();
      expect(
        tester
            .widget<FilledButton>(find.widgetWithText(FilledButton, 'Gửi'))
            .onPressed,
        isNotNull,
      );
      await tester.tap(find.byTooltip('Xóa hội thoại'));
      await tester.pumpAndSettle();
      await confirm(tester, 'Xóa');
      expect(api.deleted, isTrue);
      expect(find.byType(ConversationScreen), findsNothing);
    },
  );
  testWidgets('Unavailable AI never substitutes a synthetic answer', (
    tester,
  ) async {
    final api = AiUiApi()..unavailable = true;
    await bootAi(tester, api: api);
    await tester.enterText(
      find.widgetWithText(TextField, 'Câu hỏi của bạn'),
      'Câu hỏi',
    );
    await tester.tap(find.widgetWithText(FilledButton, 'Gửi'));
    await tester.pumpAndSettle();
    expect(find.text(AiUiApi.answer), findsNothing);
    expect(find.textContaining('AI chưa sẵn sàng.'), findsOneWidget);
  });
  testWidgets(
    'Admin role refresh exposes document workflow and publication remains separate',
    (tester) async {
      final (api, _) = await bootAi(tester, conversation: false);
      expect(find.text('Tài liệu kiến thức'), findsNothing);
      api.admin = true;
      await tester.tap(find.byTooltip('Làm mới hội thoại'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Tài liệu kiến thức'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(FilledButton, 'Duyệt'));
      await tester.pumpAndSettle();
      await confirm(tester, 'Duyệt');
      expect(api.operations.where((s) => s.endsWith('/index')), isEmpty);
      await tester.tap(find.widgetWithText(FilledButton, 'Lập chỉ mục'));
      await tester.pumpAndSettle();
      await confirm(tester, 'Lập chỉ mục');
      expect(find.widgetWithText(FilledButton, 'Công bố'), findsNothing);
      api.indexDone = true;
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      expect(api.published, isFalse);
      await tester.tap(find.widgetWithText(FilledButton, 'Công bố'));
      await tester.pumpAndSettle();
      await confirm(tester, 'Công bố');
      expect(api.published, isTrue);
      api.admin = false;
      await tester.pump(const Duration(seconds: 5));
      await tester.pumpAndSettle();
      expect(find.byType(KnowledgePage), findsNothing);
      expect(find.text('Tài liệu thử'), findsNothing);
    },
  );
  testWidgets(
    'Knowledge upload uses validated metadata and a user-selected file',
    (tester) async {
      final api = AiUiApi()..admin = true;
      final (_, session) = await bootAi(tester, api: api, conversation: false);
      final nav = tester.state<NavigatorState>(find.byType(Navigator));
      unawaited(
        nav.push(
          MaterialPageRoute<void>(
            builder: (_) => KnowledgePage(
              session: session,
              chooseFile: () async => PickedKnowledge(
                'source.txt',
                'text/plain',
                Uint8List.fromList(utf8.encode('Dữ liệu tài liệu mô phỏng.')),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(FilledButton, 'Tải tài liệu'));
      await tester.pumpAndSettle();
      await tester.enterText(
        find.widgetWithText(TextFormField, 'Tên tài liệu'),
        'Tài liệu mới',
      );
      await tester.enterText(
        find.widgetWithText(TextFormField, 'Nhà xuất bản'),
        'Nhà xuất bản',
      );
      await tester.enterText(
        find.widgetWithText(TextFormField, 'Phiên bản'),
        '1.0',
      );
      await tester.ensureVisible(
        find.widgetWithText(OutlinedButton, 'Chọn PDF hoặc TXT'),
      );
      await tester.pumpAndSettle();
      await tester.tap(
        find.widgetWithText(OutlinedButton, 'Chọn PDF hoặc TXT'),
      );
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.widgetWithText(FilledButton, 'Tải lên'));
      await tester.tap(find.widgetWithText(FilledButton, 'Tải lên'));
      await tester.pumpAndSettle();
      expect(api.uploaded, {
        'title': 'Tài liệu mới',
        'publisher': 'Nhà xuất bản',
        'version': '1.0',
      });
      expect(find.byType(UploadKnowledgeDialog), findsNothing);
    },
  );
}
