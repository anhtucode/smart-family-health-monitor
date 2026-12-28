import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:family_health/main.dart';
import 'package:family_health/session.dart';

import 'history_test.dart' show HistoryApi;
import 'grants_test.dart' show GrantApi, managementFixture;
import 'ai_ui_test.dart' show AiUiApi;

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUpAll(() async {
    final fonts = FontLoader('Roboto')
      ..addFont(rootBundle.load('assets/fonts/Roboto-Regular.ttf'))
      ..addFont(rootBundle.load('assets/fonts/Roboto-Bold.ttf'));
    await fonts.load();
    final icons = FontLoader('MaterialIcons')
      ..addFont(rootBundle.load('fonts/MaterialIcons-Regular.otf'));
    await icons.load();
  });
  for (final mobile in [false, true]) {
    testWidgets(
      'Render ${mobile ? 'mobile' : 'desktop'} login and monitoring without overflow',
      (tester) async {
        tester.view.physicalSize = mobile
            ? const Size(412, 892)
            : const Size(1280, 820);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        final api = HistoryApi();
        final session = AppSession(api);
        final key = GlobalKey();
        await tester.pumpWidget(
          RepaintBoundary(
            key: key,
            child: FamilyHealthApp(session: session),
          ),
        );
        await tester.pumpAndSettle();
        final suffix = mobile ? 'mobile' : 'desktop';
        Future<void> capture(String name) async {
          await tester.runAsync(() async {
            final boundary =
                key.currentContext!.findRenderObject()!
                    as RenderRepaintBoundary;
            final image = await boundary.toImage(pixelRatio: 1);
            final bytes = await image.toByteData(
              format: ui.ImageByteFormat.png,
            );
            final file = File('../output/client-preview/$name-$suffix.png');
            await file.parent.create(recursive: true);
            await file.writeAsBytes(bytes!.buffer.asUint8List());
            image.dispose();
          });
        }

        await capture('login');
        await session.signIn('test@example.test', 'synthetic');
        await tester.pumpAndSettle();
        await tester.tap(find.text('Hồ sơ thử'));
        await tester.pumpAndSettle();
        expect(find.text('80.0 bpm'), findsOneWidget);
        await capture('monitoring');
        await tester.tap(find.text('Lịch sử'));
        await tester.pumpAndSettle();
        expect(find.text('1200 / 1202 mẫu hợp lệ'), findsOneWidget);
        await capture('history');
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox.shrink());
        session.dispose();
        final grantSession = AppSession(GrantApi());
        await tester.pumpWidget(
          RepaintBoundary(
            key: key,
            child: MaterialApp(
              debugShowCheckedModeBanner: false,
              theme: ThemeData(
                fontFamily: 'Roboto',
                useMaterial3: true,
                colorScheme: ColorScheme.fromSeed(
                  seedColor: const Color(0xFF087F8C),
                ),
                scaffoldBackgroundColor: const Color(0xFFF5F8FA),
              ),
              home: Scaffold(
                appBar: AppBar(title: const Text('Quản lý hồ sơ')),
                body: managementFixture(grantSession),
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('Sửa quyền'), findsOneWidget);
        await capture('grants');
        await tester.pumpWidget(const SizedBox.shrink());
        grantSession.dispose();
        final ai = AiUiApi()..admin = true;
        final aiSession = AppSession(ai);
        await aiSession.signIn('test@example.test', 'synthetic');
        await tester.pumpWidget(
          RepaintBoundary(
            key: key,
            child: FamilyHealthApp(session: aiSession),
          ),
        );
        await tester.pumpAndSettle();
        await tester.tap(
          find
                  .widgetWithText(NavigationDestination, 'Trợ lý AI')
                  .evaluate()
                  .isNotEmpty
              ? find.widgetWithText(NavigationDestination, 'Trợ lý AI')
              : find.text('Trợ lý AI'),
        );
        await tester.pumpAndSettle();
        await tester.tap(find.text('Hội thoại thử'));
        await tester.pumpAndSettle();
        await capture('assistant');
        await tester.tap(find.textContaining('[1] Quy trình đo PPG'));
        await tester.pumpAndSettle();
        await capture('source');
        await tester.tap(find.byType(BackButton));
        await tester.pumpAndSettle();
        await tester.tap(find.byType(BackButton));
        await tester.pumpAndSettle();
        await tester.tap(find.text('Tài liệu kiến thức'));
        await tester.pumpAndSettle();
        await capture('knowledge');
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox.shrink());
        aiSession.dispose();
      },
    );
  }
}
