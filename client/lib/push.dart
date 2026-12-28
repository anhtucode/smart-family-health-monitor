import 'dart:async';
import 'dart:collection';

import 'package:flutter/foundation.dart';

import 'api.dart';
import 'session.dart';

class PushSignal {
  final String notificationId;
  final bool opened;
  const PushSignal(this.notificationId, {this.opened = false});

  static PushSignal? parse(Map<String, dynamic> data, {bool opened = false}) {
    final id = data['notification_id'];
    if (id is! String ||
        !RegExp(r'^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$')
            .hasMatch(id))
      return null;
    return PushSignal(id.toLowerCase(), opened: opened);
  }
}

abstract class PushDevice {
  String get platform;
  String? get unavailableReason;
  bool get consented;
  Stream<void> get tokenChanges;
  Stream<PushSignal> get signals;
  Future<void> initialize();
  Future<bool> authorize();
  Future<String?> currentToken();
  Future<void> suspend();
  Future<void> dispose();
}

/// Serializes provider/token operations; every Backend call binds to the
/// initiating login. A Push ID never authorizes access to a notification.
class PushCoordinator extends ChangeNotifier {
  final AppSession session;
  final PushDevice device;
  late final StreamSubscription<void> _tokens;
  late final StreamSubscription<PushSignal> _signals;
  Future<void> _serial = Future.value();
  final LinkedHashMap<String, int> _seen = LinkedHashMap();
  String? _bearer, _endpoint, _lastToken, _pendingOpen;
  int _generation = 0;
  int _sessionResets = 0;
  bool _initializing = false;
  bool _ready = false, _disposed = false, _wanted = false;
  bool busy = false, enabled = false;
  String? error, openedNotificationId;
  int notificationRevision = 0;
  int openRevision = 0;

  PushCoordinator(this.session, this.device) {
    _bearer = session.api.token;
    session.addListener(_sessionChanged);
    _tokens = device.tokenChanges.listen((_) {
      if (_wanted && session.authenticated) {
        final generation = _generation, bearer = _bearer;
        unawaited(
          _queue(() => _refresh(generation, bearer), generation: generation),
        );
      }
    }, onError: (_) => _failure('Không cập nhật được thông báo thiết bị.'));
    _signals = device.signals.listen(
      (signal) => unawaited(receive(signal)),
      onError: (_) => _failure('Không đọc được thông báo thiết bị.'),
    );
  }

  String? get unavailableReason => device.unavailableReason;
  bool get ready => _ready;
  Future<void> get settled => _serial;

  void _notify() {
    if (!_disposed) notifyListeners();
  }

  void _failure(String message) {
    if (!_disposed) {
      error = message;
      _notify();
    }
  }

  bool _current(int generation, String? bearer) =>
      !_disposed &&
      generation == _generation &&
      bearer != null &&
      session.authenticated &&
      session.api.token == bearer;

  Future<void> _queue(Future<void> Function() action, {int? generation}) {
    final next = _serial.then((_) async {
      if (_disposed) return;
      try {
        await action();
      } catch (_) {
        if (generation == null || generation == _generation) {
          _failure('Không cập nhật được cài đặt thông báo. Hãy thử lại.');
        }
      }
    });
    _serial = next;
    return next;
  }

  Future<void> initialize() async {
    if (_ready || _initializing || _disposed) return;
    _initializing = true;
    busy = true;
    error = null;
    _notify();
    try {
      await _queue(() async {
        await device.initialize();
        if (!_disposed) _ready = true;
      });
      if (_disposed) return;
      if (_ready &&
          _sessionResets == 0 &&
          session.authenticated &&
          device.consented &&
          unavailableReason == null) {
        await enable(requestPermission: false);
      }
      final pending = _pendingOpen;
      if (pending != null && session.authenticated) {
        _pendingOpen = null;
        await receive(PushSignal(pending, opened: true));
      }
    } catch (_) {
      _failure('Chưa kết nối được dịch vụ thông báo thiết bị.');
    } finally {
      _initializing = false;
      if (!_disposed) {
        busy = false;
        _notify();
      }
    }
  }

  void _sessionChanged() {
    final current = session.api.token;
    if (current == _bearer) return;
    final previous = _bearer;
    _bearer = current;
    _generation++;
    _endpoint = _lastToken = openedNotificationId = null;
    _seen.clear();
    openRevision = 0;
    enabled = busy = false;
    error = null;
    if (previous != null) {
      _wanted = false;
      _pendingOpen = null;
      _sessionResets++;
      final generation = _generation;
      unawaited(
        _queue(() async {
          // Keep this provider reset even if another account logs in while an
          // old permission dialog/registration is still pending. Queue ordering
          // ensures a later explicit enable runs after the reset.
          try {
            await device.suspend();
          } finally {
            _sessionResets--;
          }
        }, generation: generation),
      );
    }
    if (current != null && _ready) {
      if (previous == null &&
          _sessionResets == 0 &&
          device.consented &&
          unavailableReason == null) {
        unawaited(enable(requestPermission: false));
      }
      final pending = _pendingOpen;
      if (pending != null) {
        _pendingOpen = null;
        unawaited(receive(PushSignal(pending, opened: true)));
      }
    }
    _notify();
  }

  Future<void> enable({bool requestPermission = true}) async {
    if (!_ready || unavailableReason != null || !session.authenticated) return;
    final generation = ++_generation, bearer = _bearer;
    _wanted = true;
    busy = true;
    error = null;
    _notify();
    return _queue(() async {
      try {
        if (!_current(generation, bearer)) return;
        final allowed = requestPermission
            ? await device.authorize()
            : device.consented;
        if (!_current(generation, bearer)) return;
        if (!allowed) {
          _wanted = enabled = false;
          error = 'Chưa được cấp quyền thông báo trên thiết bị này.';
          return;
        }
        await _refresh(generation, bearer);
      } finally {
        if (_current(generation, bearer)) {
          busy = false;
          _notify();
        }
      }
    }, generation: generation);
  }

  Future<void> _refresh(int generation, String? bearer) async {
    if (!_current(generation, bearer) || !_wanted) return;
    // Read the latest SDK token instead of trusting the ordering of queued
    // refresh events. An old event cannot replace a newer registration.
    final token = await device.currentToken();
    if (!_current(generation, bearer) || !_wanted) return;
    if (token == null || token.isEmpty || token.length > 4096) {
      enabled = false;
      _notify();
      throw const ApiError(0, 'NO_PUSH_TOKEN', 'Chưa đăng ký được thông báo.');
    }
    if (enabled && token == _lastToken && _endpoint != null) return;
    final old = _endpoint;
    if (old != null) {
      await session.call('DELETE', '/api/push-endpoints/$old');
      if (!_current(generation, bearer) || !_wanted) return;
      _endpoint = _lastToken = null;
      enabled = false;
    }
    final response = object(
      await session.call(
        'POST',
        '/api/push-endpoints',
        body: {'platform': device.platform, 'token': token},
      ),
    );
    final id = response['endpoint_id'];
    if (id is! String ||
        !RegExp(r'^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$')
            .hasMatch(id)) {
      throw const ApiError(
        0,
        'INVALID_RESPONSE',
        'Đăng ký thông báo không hợp lệ.',
      );
    }
    if (!_current(generation, bearer) || !_wanted) {
      // A toggle-off can race a successful registration. Compensate only with
      // the same login; never make a write using a replacement account.
      if (!_disposed && session.authenticated && session.api.token == bearer) {
        await session.call('DELETE', '/api/push-endpoints/$id');
      }
      return;
    }
    _endpoint = id;
    _lastToken = token;
    enabled = true;
    error = null;
    _notify();
  }

  Future<void> disable() async {
    if (!session.authenticated) return;
    final generation = ++_generation, bearer = _bearer;
    _wanted = enabled = false;
    busy = true;
    error = null;
    _notify();
    return _queue(() async {
      try {
        if (!_current(generation, bearer)) return;
        final endpoint = _endpoint;
        try {
          await device.suspend();
        } finally {
          if (_current(generation, bearer) && endpoint != null) {
            await session.call('DELETE', '/api/push-endpoints/$endpoint');
          }
        }
      } finally {
        if (_current(generation, bearer)) {
          _endpoint = _lastToken = null;
          busy = false;
          _notify();
        }
      }
    }, generation: generation);
  }

  Future<void> receive(PushSignal signal) async {
    // Validate even direct adapter callbacks; never put a URL or arbitrary path
    // from a provider payload into an authenticated Backend request.
    final parsed = PushSignal.parse({
      'notification_id': signal.notificationId,
    }, opened: signal.opened);
    if (_disposed || parsed == null) return;
    final id = parsed.notificationId;
    if (!session.authenticated) {
      if (signal.opened) _pendingOpen = id;
      return;
    }
    if (!signal.opened && !_wanted) return;
    final flag = signal.opened ? 2 : 1;
    if (!signal.opened && ((_seen[id] ?? 0) & flag) != 0) return;
    _seen[id] = (_seen[id] ?? 0) | flag;
    while (_seen.length > 128) {
      _seen.remove(_seen.keys.first);
    }
    final bearer = session.api.token;
    try {
      final notification = object(
        await session.call('GET', '/api/notifications/$id'),
      );
      if (_disposed || !session.authenticated || session.api.token != bearer)
        return;
      if (notification['notification_id'] != id) return;
      notificationRevision++;
      if (signal.opened) {
        openedNotificationId = id;
        openRevision++;
      }
      _notify();
    } catch (_) {
      if (!_disposed && session.api.token == bearer && signal.opened) {
        _failure(
          'Thông báo này không còn khả dụng hoặc chưa kết nối được máy chủ.',
        );
      }
    }
  }

  @override
  void dispose() {
    _disposed = true;
    _generation++;
    session.removeListener(_sessionChanged);
    unawaited(_tokens.cancel());
    unawaited(_signals.cancel());
    unawaited(device.dispose());
    super.dispose();
  }
}
