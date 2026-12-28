// Independent AOT test entry point. Never packaged with the user build.
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:ui' as ui;

import 'package:family_health/main.dart' as app;
import 'package:family_health/api.dart';
import 'package:family_health/session.dart';
import 'package:flutter/rendering.dart';
import 'package:material_ui/material_ui.dart';

List<Element> elements<T extends Widget>() {
  final results = <Element>[];
  void visit(Element e) {
    if (e.widget is T) results.add(e);
    e.visitChildren(visit);
  }

  WidgetsBinding.instance.rootElement?.visitChildren(visit);
  return results;
}

bool shows(String label) =>
    elements<Text>().any((e) => (e.widget as Text).data == label);

Future<void> waitFor(bool Function() ready) async {
  final end = DateTime.now().add(const Duration(seconds: 25));
  while (!ready()) {
    if (DateTime.now().isAfter(end)) throw TimeoutException('UI');
    await Future<void>.delayed(const Duration(milliseconds: 100));
  }
  await Future<void>.delayed(const Duration(milliseconds: 400));
}

void setField(String label, String value) {
  final field = elements<TextField>()
      .map((e) => e.widget as TextField)
      .singleWhere((w) => w.decoration?.labelText == label);
  field.controller!.text = value;
  field.onChanged?.call(value);
}

void press(String label) {
  final text = elements<Text>().singleWhere(
    (e) => (e.widget as Text).data == label,
  );
  final button =
      text.findAncestorWidgetOfExactType<TextButton>() ??
      text.findAncestorWidgetOfExactType<FilledButton>();
  if (button != null) {
    button.onPressed!();
    return;
  }
  // FilledButton.icon may be a private subclass.
  text.visitAncestorElements((element) {
    final widget = element.widget;
    if (widget is FilledButton) {
      widget.onPressed!();
      return false;
    }
    return true;
  });
}

final captureKey = GlobalKey();

Future<void> capture(String file) async {
  final boundary =
      captureKey.currentContext!.findRenderObject() as RenderRepaintBoundary;
  final image = await boundary.toImage();
  try {
    final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
    await File(file).writeAsBytes(bytes!.buffer.asUint8List(), flush: true);
  } finally {
    image.dispose();
  }
}

Future<void> main() async {
  final run = Platform.environment['FH_WINDOWS_FIXTURE'] ?? '';
  if (!RegExp(r'^[0-9a-f]{32}$').hasMatch(run) ||
      const String.fromEnvironment('API_BASE_URL') !=
          'https://localhost:8443') {
    exit(2);
  }
  final trace = File('check.txt');
  void step(String s) =>
      trace.writeAsStringSync('$s\n', mode: FileMode.append, flush: true);
  AppSession? active;
  var ok = false;
  var errors = 0;
  try {
    await app.main();
    FlutterError.onError = (_) => errors++;
    await waitFor(() => shows('Đăng nhập'));
    final liveApp =
        elements<app.FamilyHealthApp>().single.widget as app.FamilyHealthApp;
    final session = liveApp.session;
    active = session;
    runApp(RepaintBoundary(key: captureKey, child: liveApp));
    await WidgetsBinding.instance.endOfFrame;
    await waitFor(() => shows('Đăng nhập'));
    step('login');
    await capture('login.png');
    press('Chưa có tài khoản? Đăng ký');
    await waitFor(() => shows('Tạo tài khoản'));
    final random = Random.secure();
    final password = base64Url.encode(
      List.generate(30, (_) => random.nextInt(256)),
    );
    final email = 'win-$run@example.test';
    setField('Họ và tên', 'Tài khoản kiểm thử');
    setField('Email', email);
    setField('Mật khẩu', password);
    step('register');
    press('Tạo tài khoản');
    await waitFor(
      () => shows('Chưa có hồ sơ. Tạo hồ sơ hoặc nhờ người quản lý cấp quyền.'),
    );
    step('create');
    press('Tạo hồ sơ');
    await waitFor(() => shows('Tạo hồ sơ sức khỏe'));
    const profileName = 'Hồ sơ mô phỏng Windows';
    setField('Họ và tên người được theo dõi', profileName);
    press('Lưu');
    await waitFor(() => shows(profileName));
    step('profile');
    await capture('profile.png');
    final row = objects(await session.call('GET', '/api/profiles')).single;
    if (row['full_name'] != profileName) throw StateError('Wrong profile');
    final frame = await session.api
        .monitor(row['profile_id'] as String)
        .first
        .timeout(const Duration(seconds: 20));
    if (frame.isEmpty) throw StateError('Missing WSS state');
    step('wss');
    await session.logout();
    await waitFor(() => shows('Đăng nhập'));
    setField('Email', email);
    setField('Mật khẩu', password);
    press('Đăng nhập');
    await waitFor(() => shows(profileName));
    step('relogin');
    await session.logout();
    await waitFor(() => shows('Đăng nhập'));
    if (session.authenticated || errors != 0) throw StateError('Unclean run');
    step('pass');
    ok = true;
  } catch (e) {
    step('failure ${e.runtimeType}');
  } finally {
    if (active != null && active.authenticated) {
      try {
        await active.logout();
      } catch (_) {
        ok = false;
      }
    }
    exit(ok ? 0 : 1);
  }
}
