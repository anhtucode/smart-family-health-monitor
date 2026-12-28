// Local-only AOT integration entry point, separate from the app distributed to users.
import 'dart:async';
import 'dart:io';

import 'package:family_health/api.dart';
import 'package:family_health/chat.dart';
import 'package:family_health/knowledge.dart';
import 'package:family_health/main.dart' as app;
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'native_check.dart'
    show elements, captureKey, capture, waitFor, shows, setField;
import 'monitor_check.dart' show click, labels;

void mark(String phase) =>
    File('progress.txt')
        .writeAsStringSync('$phase\n', mode: FileMode.append, flush: true);

void icon(String tooltip) => elements<IconButton>()
    .map((e) => e.widget as IconButton)
    .singleWhere((w) => w.tooltip == tooltip)
    .onPressed!();

bool messageHas(String text) => elements<SelectableText>().any(
  (e) => ((e.widget as SelectableText).data ?? '').contains(text),
);

Future<void> ask(String question) async {
  await waitFor(() => shows('Gửi'));
  setField('Câu hỏi của bạn', question);
  click('Gửi');
  await waitFor(() => !shows('Gửi'));
  final end = DateTime.now().add(const Duration(seconds: 175));
  while (!shows('Gửi')) {
    if (DateTime.now().isAfter(end)) throw TimeoutException('model');
    await Future<void>.delayed(const Duration(milliseconds: 250));
  }
  await waitFor(() => messageHas('[1]'));
}

Future<void> main() async {
  final env = Platform.environment;
  if (env['FH_WIN_READER'] == null ||
      env['FH_WIN_OWNER'] == null ||
      const String.fromEnvironment('API_BASE_URL') != 'https://localhost:8443')
    exit(2);
  var errors = 0;
  try {
    await app.main();
    FlutterError.onError = (_) => errors++;
    await waitFor(() => shows('Đăng nhập'));
    final root =
        elements<app.FamilyHealthApp>().single.widget as app.FamilyHealthApp;
    final session = root.session;
    session.api.token = env['FH_WIN_READER'];
    session.user = object(await session.call('GET', '/api/auth/me'));
    final admin = NativeHealthApi(
      Uri.parse('https://localhost:8443'),
      trustedCa: (await rootBundle.load('assets/local-ca.pem')).buffer
          .asUint8List(),
    );
    admin.token = env['FH_WIN_OWNER'];
    runApp(RepaintBoundary(key: captureKey, child: root));
    await waitFor(() => elements<NavigationRail>().length == 1);
    final rail = elements<NavigationRail>().single.widget as NavigationRail;
    rail.onDestinationSelected!(
      rail.destinations.indexWhere(
        (item) => (item.label as Text).data == 'Trợ lý AI',
      ),
    );
    await waitFor(() => shows('Hội thoại mới'));
    click('Hội thoại mới');
    await waitFor(() => shows('Chưa chọn hồ sơ • Có thể hỏi kiến thức chung'));
    mark('chat');
    click('Chưa chọn hồ sơ • Có thể hỏi kiến thức chung');
    await waitFor(() => elements<CheckboxListTile>().length == 1);
    final choice =
        elements<CheckboxListTile>().single.widget as CheckboxListTile;
    if ((choice.title as Text).data != 'Hồ sơ AI mô phỏng')
      throw StateError('Unexpected profile');
    choice.onChanged!(true);
    await waitFor(() => shows('Đang hỏi về Hồ sơ AI mô phỏng'));
    click('Đang hỏi về Hồ sơ AI mô phỏng');
    mark('selected');
    await ask(env['FH_WIN_QUESTION']!);
    mark('answered');
    if (!messageHas('4/7 mẫu hợp lệ.') ||
        !messageHas('Nhịp tim trung bình 85 bpm; SpO₂ trung bình 97.5%.')) {
      throw StateError('Unexpected averages');
    }
    String citation() => labels().singleWhere(
      (t) =>
          t.startsWith('[1] ' + env['FH_WIN_TITLE']!) && t.endsWith('Trang 2'),
    );
    final link = citation();
    final room =
        elements<ConversationScreen>().single.widget as ConversationScreen;
    final id = room.conversation['conversation_id'];
    final messages = object(
      await session.call('GET', '/api/ai/conversations/$id/messages'),
    );
    final answer = objects(messages['items'])
        .singleWhere((m) => m['role'] == 'ASSISTANT');
    final citationRow = objects(answer['citations']).single;
    if (answer['status'] != 'COMPLETED' ||
        !messageHas(answer['content'] as String) ||
        citationRow['document_id'] != env['FH_WIN_DOC'] ||
        citationRow['source_page'] != 2 ||
        citationRow['chunk_id'] != env['FH_WIN_CHUNK'])
      throw StateError('Citation mismatch');
    await capture('windows-chat.png');
    mark('hybrid');
    icon('Lưu trữ hội thoại');
    await waitFor(() => shows('Hội thoại đã lưu trữ'));
    icon('Mở lại hội thoại');
    await waitFor(() => shows(link) && !shows('Hội thoại đã lưu trữ'));
    mark('reopen');
    click(link);
    await waitFor(
      () => shows('Trang 2 / 2') && elements<InteractiveViewer>().isNotEmpty,
    );
    final source = elements<SourceScreen>().single.widget as SourceScreen;
    if (source.document != env['FH_WIN_DOC'] || source.initialPage != 2)
      throw StateError('Wrong source');
    await capture('windows-source.png');
    mark('source');
    icon('Trang PDF trước');
    await waitFor(
      () => shows('Trang 1 / 2') && elements<InteractiveViewer>().isNotEmpty,
    );
    icon('Trang PDF sau');
    await waitFor(
      () => shows('Trang 2 / 2') && elements<InteractiveViewer>().isNotEmpty,
    );
    mark('paging');
    await admin.request(
      'PUT',
      '/api/knowledge/documents/' + source.document + '/publication',
      body: {'effective': false},
    );
    await waitFor(
      () => shows('Thử lại') && elements<InteractiveViewer>().isEmpty,
    );
    Navigator.of(elements<SourceScreen>().single).pop();
    await waitFor(
      () => messageHas('nguồn kiến thức liên quan không còn hiệu lực'),
    );
    if (shows(link) || messageHas('85 bpm'))
      throw StateError('Visible answer after withdrawal');
    mark('withdrawn');
    await admin.request(
      'DELETE',
      '/api/profiles/' +
          env['FH_WIN_PROFILE']! +
          '/grants/' +
          env['FH_WIN_UID']!,
    );
    await waitFor(() => messageHas('không còn quyền xem hồ sơ liên quan'));
    if (shows(link) || messageHas('85 bpm'))
      throw StateError('Visible answer after revoke');
    mark('revoked');
    icon('Xóa hội thoại');
    await waitFor(() => shows('Xóa hội thoại?'));
    click('Xóa');
    await waitFor(() => shows('Chưa có hội thoại. Bắt đầu bằng một câu hỏi.'));
    admin.dispose();
    if (errors != 0) throw StateError('Framework errors');
    mark('deleted');
    exit(0);
  } catch (e, stack) {
    File('failure-stack.txt').writeAsStringSync(stack.toString());
    mark('failure ${e.runtimeType}');
    exit(1);
  }
}
