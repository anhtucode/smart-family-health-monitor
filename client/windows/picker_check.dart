// Independent QA entry point, excluded from lib/main.dart and the release.
import 'dart:convert';
import 'dart:io';

import 'package:family_health/api.dart';
import 'package:family_health/device_qr.dart';
import 'package:family_health/knowledge.dart';
import 'package:family_health/main.dart' as app;
import 'package:family_health/management.dart';
import 'package:material_ui/material_ui.dart';

import 'monitor_check.dart' show click;
import 'native_check.dart'
    show capture, captureKey, elements, setField, shows, waitFor;

void step(String label) =>
    File('progress.txt')
        .writeAsStringSync('$label\n', mode: FileMode.append, flush: true);

Future<void> main() async {
  if (const String.fromEnvironment('API_BASE_URL') !=
          'https://localhost:8443' ||
      Platform.environment['FH_PICKER_RUN'] == null) {
    exit(2);
  }
  var errors = 0;
  try {
    await app.main();
    FlutterError.onError = (_) => errors++;
    await waitFor(() => shows('Đăng nhập'));
    final window =
        elements<app.FamilyHealthApp>().single.widget as app.FamilyHealthApp;
    final session = window.session;
    step('cancel-image');
    if (await chooseDeviceImage() != null) throw StateError('Cancel image');
    step('cancel-document');
    if (await pickKnowledgeFile() != null) throw StateError('Cancel document');
    step('select-text');
    final txt = await pickKnowledgeFile();
    if (txt == null ||
        txt.media != 'text/plain' ||
        txt.name != 'Tín hiệu thử.txt' ||
        utf8.decode(txt.bytes) != 'Kiểm thử chọn tệp UTF-8 trên Windows.') {
      throw StateError('Wrong text file');
    }
    step('text-verified');
    if (Platform.environment['FH_PICKER_RUN'] == 'probe') {
      if (errors != 0) throw StateError('Unexpected Flutter error');
      exit(0);
    }
    session.api.token = Platform.environment['FH_PICKER_TOKEN']!;
    session.user = object(await session.call('GET', '/api/auth/me'));
    final profile = objects(await session.call('GET', '/api/profiles')).single;
    final id = profile['profile_id'] as String;
    final rights = object(
      await session.call('GET', '/api/profiles/$id/permissions'),
    );
    if (rights['MANAGE_DEVICE'] != true ||
        session.user!['knowledge_admin'] != true) {
      throw StateError('Missing test permission');
    }
    void display(Widget body) => runApp(
      RepaintBoundary(
        key: captureKey,
        child: MaterialApp(
          debugShowCheckedModeBanner: false,
          theme: ThemeData(
            fontFamily: 'Roboto',
            useMaterial3: true,
            colorScheme: ColorScheme.fromSeed(
              seedColor: const Color(0xFF087F8C),
            ),
          ),
          home: Scaffold(body: body),
        ),
      ),
    );
    display(
      ManagementPage(
        session: session,
        profile: id,
        name: 'Hồ sơ thử',
        rights: rights,
      ),
    );
    await waitFor(() => shows('Chọn ảnh QR'));
    step('select-qr');
    click('Chọn ảnh QR');
    await waitFor(() => shows('Nhận thiết bị từ ảnh QR?'));
    await capture('qr-confirm.png');
    if (objects(await session.call('GET', '/api/devices')).isNotEmpty) {
      throw StateError('Claim before confirmation');
    }
    step('confirm-qr');
    click('Nhận thiết bị');
    await waitFor(() => shows('Gán vào hồ sơ'));
    if (objects(await session.call('GET', '/api/devices')).length != 1) {
      throw StateError('Unexpected device count');
    }
    step('claimed');
    display(KnowledgePage(session: session));
    await waitFor(() => shows('Tải tài liệu'));
    click('Tải tài liệu');
    await waitFor(() => shows('Chọn PDF hoặc TXT'));
    final title = Platform.environment['FH_PICKER_TITLE']!;
    setField('Tên tài liệu', title);
    setField('Nhà xuất bản', 'Smart Family Health');
    setField('Phiên bản', 'QA-1');
    step('select-pdf');
    click('Chọn PDF hoặc TXT');
    await waitFor(() => shows('Tài liệu thử.pdf'));
    step('pdf-selected');
    click('Tải lên');
    await waitFor(() => shows(title) && !shows('Tải tài liệu kiến thức'));
    if (errors != 0) throw StateError('Unexpected Flutter error');
    step('uploaded');
    exit(0);
  } catch (error) {
    step('failure-' + error.runtimeType.toString());
    exit(1);
  }
}
