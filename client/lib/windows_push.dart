import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'push.dart';

abstract class WindowsPushTransport {
  Stream<Map<String, dynamic>> get events;
  Future<Object?> request(String operation);
  Future<void> dispose();
}

/// A private redirected pipe to the helper shipped beside the Windows app.
/// Backend credentials and login tokens never enter this process.
class WindowsPushProcess implements WindowsPushTransport {
  final String executable, remoteId;
  final _events = StreamController<Map<String, dynamic>>.broadcast();
  final Map<int, Completer<Object?>> _pending = {};
  Process? _process;
  Future<void>? _starting;
  StreamSubscription<String>? _output;
  int _next = 0;
  bool _disposed = false, _failed = false;

  WindowsPushProcess(this.executable, this.remoteId);
  @override
  Stream<Map<String, dynamic>> get events => _events.stream;

  Future<void> _start() => _starting ??= () async {
    if (_disposed) throw StateError('Windows Push closed');
    final process = await Process.start(executable, ['--serve', remoteId]);
    if (_disposed) {
      process.kill();
      throw StateError('Windows Push closed');
    }
    _process = process;
    unawaited(process.stderr.drain<void>());
    _output = process.stdout
        .transform(utf8.decoder)
        .transform(const LineSplitter())
        .listen(
          (line) {
            try {
              if (line.length > 8192) throw const FormatException();
              final data = jsonDecode(line);
              if (data is! Map<String, dynamic>) throw const FormatException();
              if (data['event'] == 'signal') {
                if (!_disposed) _events.add(data);
                return;
              }
              final id = data['id'];
              final pending = id is int ? _pending.remove(id) : null;
              if (pending != null) {
                if (data.containsKey('error')) {
                  pending.completeError(
                    StateError('Windows Push request failed'),
                  );
                } else {
                  pending.complete(data['result']);
                }
              }
            } catch (_) {
              _fail();
            }
          },
          onError: (_) => _fail(),
          onDone: _fail,
        );
    unawaited(process.exitCode.then((_) => _fail()));
  }();

  void _fail() {
    for (final pending in _pending.values) {
      pending.completeError(StateError('Windows Push disconnected'));
    }
    _pending.clear();
    if (!_disposed && !_failed) {
      _failed = true;
      _events.addError(StateError('Windows Push disconnected'));
    }
  }

  @override
  Future<Object?> request(String operation) async {
    await _start();
    if (_disposed || _failed) throw StateError('Windows Push closed');
    final id = ++_next;
    final result = Completer<Object?>();
    _pending[id] = result;
    try {
      _process!.stdin.writeln(jsonEncode({'id': id, 'op': operation}));
      unawaited(
        _process!.stdin.flush().catchError((Object _) {
          _fail();
        }),
      );
      return await result.future.timeout(const Duration(seconds: 45));
    } finally {
      _pending.remove(id);
    }
  }

  @override
  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    _fail();
    await _output?.cancel();
    try {
      await _process?.stdin.close();
    } catch (_) {
      _process?.kill();
    }
    if (_process != null) {
      try {
        await _process!.exitCode.timeout(const Duration(seconds: 3));
      } catch (_) {
        _process!.kill();
      }
    }
    await _events.close();
  }
}

class WindowsPushDevice extends PushDevice {
  final WindowsPushTransport transport;
  final bool enabledForBuild, windows;
  final String remoteId;
  final _tokens = StreamController<void>.broadcast();
  final _signals = StreamController<PushSignal>.broadcast();
  StreamSubscription<Map<String, dynamic>>? _subscription;
  Timer? _renew;
  bool _consented = false, _initialized = false, _disposed = false;
  int _generation = 0;
  String? _unavailable;

  WindowsPushDevice({
    WindowsPushTransport? transport,
    this.enabledForBuild = const bool.fromEnvironment('ENABLE_WINDOWS_PUSH'),
    this.remoteId = const String.fromEnvironment('WNS_REMOTE_ID'),
    bool? windows,
  }) : windows = windows ?? Platform.isWindows,
       transport =
           transport ??
           WindowsPushProcess(
             '${File(Platform.resolvedExecutable).parent.path}/notifications/family_health_notifications.exe',
             remoteId,
           );

  @override
  String get platform => 'WINDOWS';
  @override
  bool get consented => _consented;
  @override
  Stream<void> get tokenChanges => _tokens.stream;
  @override
  Stream<PushSignal> get signals => _signals.stream;
  @override
  String? get unavailableReason => !windows
      ? 'Thông báo Windows chỉ dùng trên Windows.'
      : !enabledForBuild ||
            !RegExp(r'^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$')
                .hasMatch(remoteId) ||
            remoteId == '00000000-0000-0000-0000-000000000000'
      ? 'Bản cài này chưa được cấu hình nhận thông báo Windows.'
      : _unavailable;

  @override
  Future<void> initialize() async {
    if (_disposed || _initialized || unavailableReason != null) return;
    try {
      final response = await transport.request('probe');
      if (_disposed) return;
      if (response is! Map || response['supported'] != true) {
        _unavailable =
            'Windows hiện tại chưa hỗ trợ thông báo cho bản cài này.';
        return;
      }
      _subscription = transport.events.listen(
        (data) {
          if (_disposed || !_consented) return;
          final signal = PushSignal.parse(data, opened: data['opened'] == true);
          if (signal != null) _signals.add(signal);
        },
        onError: (_) {
          if (_disposed) return;
          _consented = false;
          _generation++;
          _unavailable = 'Dịch vụ thông báo đã ngắt. Hãy mở lại ứng dụng.';
          _renew?.cancel();
          _signals.addError(StateError('Windows Push disconnected'));
          _tokens.add(null);
        },
      );
      _initialized = true;
    } catch (_) {
      _unavailable = 'Không khởi động được dịch vụ thông báo Windows.';
    }
  }

  @override
  Future<bool> authorize() async {
    if (!_initialized || _disposed || unavailableReason != null) return false;
    final generation = ++_generation;
    final allowed = await transport.request('authorize') == true;
    if (_disposed || generation != _generation) return false;
    _consented = allowed;
    if (_consented) {
      _renew?.cancel();
      _renew = Timer.periodic(const Duration(hours: 1), (_) {
        if (!_disposed && _consented) _tokens.add(null);
      });
    }
    return _consented;
  }

  @override
  Future<String?> currentToken() async {
    if (!_consented || _disposed) return null;
    final generation = _generation;
    final value = await transport.request('token');
    if (_disposed || generation != _generation || !_consented) return null;
    if (value is! String ||
        value.length > 4096 ||
        RegExp(r'\s').hasMatch(value))
      return null;
    final uri = Uri.tryParse(value);
    if (uri == null ||
        uri.scheme != 'https' ||
        uri.port != 443 ||
        uri.userInfo.isNotEmpty ||
        uri.fragment.isNotEmpty ||
        !uri.host.endsWith('.notify.windows.com'))
      return null;
    return value;
  }

  @override
  Future<void> suspend() async {
    _generation++;
    _consented = false;
    _renew?.cancel();
    _renew = null;
    if (_initialized && !_disposed) await transport.request('suspend');
  }

  @override
  Future<void> dispose() async {
    if (_disposed) return;
    _disposed = true;
    _generation++;
    _consented = false;
    _renew?.cancel();
    await _subscription?.cancel();
    await transport.dispose();
    await _tokens.close();
    await _signals.close();
  }
}
