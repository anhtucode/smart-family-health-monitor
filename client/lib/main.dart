import 'dart:convert';
import 'dart:async';
import 'dart:io' show Platform;

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';
import 'package:flutter/foundation.dart';

import 'api.dart';
import 'session.dart';
import 'screens.dart';
import 'widgets.dart';
import 'push.dart';
import 'firebase_push.dart';
import 'windows_push.dart';

Future<void> main([List<String> arguments = const []]) async {
  WidgetsFlutterBinding.ensureInitialized();
  Uint8List? ca;
  const caAsset = String.fromEnvironment('API_CA_ASSET');
  if (caAsset.isNotEmpty)
    ca = (await rootBundle.load(caAsset)).buffer.asUint8List();
  final api = NativeHealthApi(
    Uri.parse(
      const String.fromEnvironment(
        'API_BASE_URL',
        defaultValue: 'https://localhost:8443',
      ),
    ),
    trustedCa: ca,
    allowLocalHttp: const bool.fromEnvironment('ALLOW_LOCAL_HTTP'),
  );
  LicenseRegistry.addLicense(() async* {
    yield LicenseEntryWithLineBreaks([
      'Roboto',
    ], await rootBundle.loadString('assets/fonts/LICENSE.txt'));
  });
  final session = AppSession(api);
  final push = PushCoordinator(
    session,
    Platform.isWindows ? WindowsPushDevice() : FirebasePushDevice(),
  );
  runApp(FamilyHealthApp(session: session, push: push));
  unawaited(push.initialize());
  final opened = arguments
      .where((argument) => argument.startsWith('--notification-id='))
      .toList();
  if (opened.length == 1) {
    final signal = PushSignal.parse({
      'notification_id': opened.single.substring('--notification-id='.length),
    }, opened: true);
    if (signal != null) unawaited(push.receive(signal));
  }
}

class FamilyHealthApp extends StatelessWidget {
  final AppSession session;
  final PushCoordinator? push;
  const FamilyHealthApp({super.key, required this.session, this.push});
  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: session,
    builder: (context, _) => MaterialApp(
      key: ValueKey(
        session.authenticated
            ? 'user-${session.user?['user_id']}-${session.accessRevision}'
            : 'guest',
      ),
      title: 'Smart Family Health',
      debugShowCheckedModeBanner: false,
      locale: const Locale('vi'),
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      supportedLocales: const [Locale('vi'), Locale('en')],
      theme: ThemeData(
        fontFamily: 'Roboto',
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(seedColor: const Color(0xFF087F8C)),
        scaffoldBackgroundColor: const Color(0xFFF5F8FA),
        inputDecorationTheme: const InputDecorationTheme(
          border: OutlineInputBorder(),
        ),
      ),
      home: session.authenticated
          ? HomeScreen(
              key: ValueKey(session.user?['user_id']),
              session: session,
              push: push,
            )
          : LoginScreen(session: session),
    ),
  );
}

class LoginScreen extends StatefulWidget {
  final AppSession session;
  const LoginScreen({super.key, required this.session});
  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final form = GlobalKey<FormState>();
  final email = TextEditingController(),
      password = TextEditingController(),
      name = TextEditingController();
  bool register = false, busy = false, obscure = true;
  String? error;
  @override
  void dispose() {
    email.dispose();
    password.dispose();
    name.dispose();
    super.dispose();
  }

  Future<void> submit() async {
    if (!form.currentState!.validate()) return;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      if (register) {
        await widget.session.register(name.text, email.text, password.text);
      } else {
        await widget.session.signIn(email.text, password.text);
      }
    } catch (e) {
      if (mounted) setState(() => error = friendlyError(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 440),
          child: Card(
            child: Padding(
              padding: const EdgeInsets.all(28),
              child: Form(
                key: form,
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Icon(Icons.monitor_heart_outlined, size: 52),
                    const SizedBox(height: 12),
                    Text(
                      'Smart Family Health',
                      textAlign: TextAlign.center,
                      style: Theme.of(context).textTheme.headlineSmall,
                    ),
                    const SizedBox(height: 8),
                    const Text(
                      'Theo dõi sức khỏe và kết nối người thân',
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 28),
                    if (register) ...[
                      TextFormField(
                        controller: name,
                        decoration: const InputDecoration(
                          labelText: 'Họ và tên',
                        ),
                        validator: (v) => v == null || v.trim().isEmpty
                            ? 'Nhập họ và tên'
                            : null,
                      ),
                      const SizedBox(height: 16),
                    ],
                    TextFormField(
                      controller: email,
                      keyboardType: TextInputType.emailAddress,
                      autofillHints: const [AutofillHints.username],
                      decoration: const InputDecoration(labelText: 'Email'),
                      validator: (v) => v != null && v.contains('@')
                          ? null
                          : 'Nhập email hợp lệ',
                    ),
                    const SizedBox(height: 16),
                    TextFormField(
                      controller: password,
                      obscureText: obscure,
                      autofillHints: const [AutofillHints.password],
                      decoration: InputDecoration(
                        labelText: 'Mật khẩu',
                        suffixIcon: IconButton(
                          onPressed: () => setState(() => obscure = !obscure),
                          icon: Icon(
                            obscure
                                ? Icons.visibility_outlined
                                : Icons.visibility_off_outlined,
                          ),
                        ),
                      ),
                      validator: (v) => v == null || v.isEmpty
                          ? 'Nhập mật khẩu'
                          : register &&
                                (v.length < 12 || utf8.encode(v).length > 72)
                          ? 'Từ 12 ký tự, tối đa 72 byte UTF-8'
                          : null,
                      onFieldSubmitted: (_) {
                        if (!busy) submit();
                      },
                    ),
                    if (error != null)
                      Padding(
                        padding: const EdgeInsets.only(top: 16),
                        child: Text(
                          error!,
                          style: TextStyle(
                            color: Theme.of(context).colorScheme.error,
                          ),
                        ),
                      ),
                    const SizedBox(height: 24),
                    FilledButton(
                      onPressed: busy ? null : submit,
                      child: Padding(
                        padding: const EdgeInsets.all(12),
                        child: busy
                            ? const SizedBox(
                                width: 20,
                                height: 20,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                ),
                              )
                            : Text(register ? 'Tạo tài khoản' : 'Đăng nhập'),
                      ),
                    ),
                    TextButton(
                      onPressed: busy
                          ? null
                          : () => setState(() {
                              register = !register;
                              error = null;
                            }),
                      child: Text(
                        register
                            ? 'Đã có tài khoản? Đăng nhập'
                            : 'Chưa có tài khoản? Đăng ký',
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}
