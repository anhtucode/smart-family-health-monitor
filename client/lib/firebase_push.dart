import 'dart:async';
import 'dart:io';

import 'package:firebase_core/firebase_core.dart';
import 'package:firebase_messaging/firebase_messaging.dart';

import 'push.dart';

class FirebasePushDevice extends PushDevice {
  @override
  String get platform => 'ANDROID';
  static const configured =
      bool.fromEnvironment('ENABLE_ANDROID_PUSH') &&
      String.fromEnvironment('FIREBASE_API_KEY') != '' &&
      String.fromEnvironment('FIREBASE_APP_ID') != '' &&
      String.fromEnvironment('FIREBASE_PROJECT_ID') != '' &&
      String.fromEnvironment('FIREBASE_MESSAGING_SENDER_ID') != '';
  final _tokens = StreamController<void>.broadcast();
  final _signals = StreamController<PushSignal>.broadcast();
  final List<StreamSubscription<dynamic>> _subscriptions = [];
  FirebaseMessaging? _messaging;
  String? _fid;
  Completer<String>? _registration;
  bool _consented = false, _disposed = false;

  @override
  String? get unavailableReason => !Platform.isAndroid
      ? 'Thông báo thiết bị chưa được cấu hình cho nền tảng này.'
      : !configured
      ? 'Bản cài này chưa được cấu hình nhận thông báo thiết bị.'
      : null;
  @override
  bool get consented => _consented;
  @override
  Stream<void> get tokenChanges => _tokens.stream;
  @override
  Stream<PushSignal> get signals => _signals.stream;

  void _emit(RemoteMessage message, {bool opened = false}) {
    final signal = PushSignal.parse(message.data, opened: opened);
    if (!_disposed && signal != null) _signals.add(signal);
  }

  @override
  Future<void> initialize() async {
    if (unavailableReason != null) return;
    if (Firebase.apps.isEmpty)
      await Firebase.initializeApp(
        options: const FirebaseOptions(
          apiKey: String.fromEnvironment('FIREBASE_API_KEY'),
          appId: String.fromEnvironment('FIREBASE_APP_ID'),
          messagingSenderId: String.fromEnvironment(
            'FIREBASE_MESSAGING_SENDER_ID',
          ),
          projectId: String.fromEnvironment('FIREBASE_PROJECT_ID'),
        ),
      ).timeout(const Duration(seconds: 15));
    if (_disposed) return;
    final options = Firebase.app().options;
    if (options.projectId !=
            const String.fromEnvironment('FIREBASE_PROJECT_ID') ||
        options.appId != const String.fromEnvironment('FIREBASE_APP_ID')) {
      throw StateError('Firebase configuration does not match this build');
    }
    for (final subscription in _subscriptions) {
      await subscription.cancel();
    }
    _subscriptions.clear();
    final messaging = _messaging = FirebaseMessaging.instance;
    _subscriptions.add(
      messaging.onRegistered.listen(
        (fid) {
          if (_disposed) return;
          _fid = fid;
          final registration = _registration;
          if (registration != null && !registration.isCompleted)
            registration.complete(fid);
          _tokens.add(null);
        },
        onError: (Object error, StackTrace stack) {
          if (!_disposed) _tokens.addError(error, stack);
        },
      ),
    );
    _subscriptions.add(
      messaging.onUnregistered.listen(
        (_) {
          _fid = null;
          _consented = false;
          if (!_disposed) _tokens.add(null);
        },
        onError: (Object error, StackTrace stack) {
          if (!_disposed) _tokens.addError(error, stack);
        },
      ),
    );
    void streamError(Object error, StackTrace stack) {
      if (!_disposed) _signals.addError(error, stack);
    }

    _subscriptions.add(
      FirebaseMessaging.onMessage.listen(_emit, onError: streamError),
    );
    _subscriptions.add(
      FirebaseMessaging.onMessageOpenedApp.listen(
        (message) => _emit(message, opened: true),
        onError: streamError,
      ),
    );
    final settings = await messaging.getNotificationSettings().timeout(
      const Duration(seconds: 8),
    );
    _consented =
        messaging.isAutoInitEnabled &&
        settings.authorizationStatus == AuthorizationStatus.authorized;
    final initial = await messaging.getInitialMessage().timeout(
      const Duration(seconds: 8),
    );
    if (initial != null) _emit(initial, opened: true);
  }

  @override
  Future<bool> authorize() async {
    final messaging = _messaging;
    if (messaging == null || _disposed) return false;
    final settings = await messaging.requestPermission(
      alert: true,
      badge: true,
      sound: true,
    );
    _consented = settings.authorizationStatus == AuthorizationStatus.authorized;
    if (_consented) await messaging.setAutoInitEnabled(true);
    return _consented;
  }

  @override
  Future<String?> currentToken() async {
    final messaging = _messaging;
    if (!_consented || messaging == null || _disposed) return null;
    if (_fid != null) return _fid;
    final registration = _registration ??= Completer<String>();
    try {
      // Subscribe before register(): the SDK returns the FID on onRegistered,
      // including a callback that arrives before register() resolves.
      await Future.wait<void>([
        messaging.register().timeout(const Duration(seconds: 15)),
        registration.future.timeout(const Duration(seconds: 15)).then((_) {}),
      ]);
      return _fid;
    } finally {
      if (identical(registration, _registration)) _registration = null;
    }
  }

  @override
  Future<void> suspend() async {
    _consented = false;
    _fid = null;
    final messaging = _messaging;
    if (messaging == null) return;
    await messaging
        .setAutoInitEnabled(false)
        .timeout(const Duration(seconds: 8));
    await messaging.unregister().timeout(const Duration(seconds: 15));
  }

  @override
  Future<void> dispose() async {
    _disposed = true;
    for (final subscription in _subscriptions) {
      await subscription.cancel();
    }
    await _tokens.close();
    await _signals.close();
  }
}
