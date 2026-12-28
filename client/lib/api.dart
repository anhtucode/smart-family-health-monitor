import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'dart:math';

typedef Json = Map<String, dynamic>;

class ApiError implements Exception {
  final int status;
  final String code;
  final String message;
  const ApiError(this.status, this.code, this.message);
  @override
  String toString() => message;
}

abstract class HealthApi {
  String? token;
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  });
  Stream<Json> monitor(String profile);
  void closeStreams();
  void dispose();
  Future<Json> uploadKnowledge(
    Map<String, String> fields,
    Uint8List bytes,
    String media,
  ) => Future.error(
    const ApiError(0, 'UNSUPPORTED', 'Không hỗ trợ tải tài liệu.'),
  );
  Future<Uint8List> previewPage(String document, int page) => Future.error(
    const ApiError(0, 'UNSUPPORTED', 'Không hỗ trợ xem trang PDF.'),
  );
}

class NativeHealthApi extends HealthApi {
  final Uri base;
  final HttpClient _client;
  final Set<WebSocket> _sockets = {};
  NativeHealthApi(
    this.base, {
    Uint8List? trustedCa,
    bool allowLocalHttp = false,
  }) : _client = HttpClient(context: _context(trustedCa)) {
    final local = {
      'localhost',
      '127.0.0.1',
      '10.0.2.2',
      '::1',
    }.contains(base.host);
    if (base.host.isEmpty ||
        base.userInfo.isNotEmpty ||
        base.hasQuery ||
        base.hasFragment ||
        (base.path.isNotEmpty && base.path != '/') ||
        (base.scheme != 'https' &&
            !(allowLocalHttp && local && base.scheme == 'http'))) {
      _client.close(force: true);
      throw const ApiError(
        0,
        'INVALID_SERVER',
        'Địa chỉ máy chủ phải là HTTPS, không có đường dẫn hoặc thông tin đăng nhập.',
      );
    }
    _client.connectionTimeout = const Duration(seconds: 8);
  }
  static SecurityContext _context(Uint8List? certificate) {
    final context = SecurityContext(withTrustedRoots: true);
    if (certificate != null) context.setTrustedCertificatesBytes(certificate);
    return context;
  }

  @override
  Future<dynamic> request(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    if (!path.startsWith('/api/')) throw ArgumentError('API path required');
    final bearer = token;
    final wait =
        method == 'POST' &&
            RegExp(r'^/api/ai/conversations/[^/]+/messages$').hasMatch(path)
        ? const Duration(seconds: 120)
        : const Duration(seconds: 15);
    HttpClientRequest? pending;
    try {
      final uri = base.replace(path: path, queryParameters: query);
      pending = await _client
          .openUrl(method, uri)
          .timeout(const Duration(seconds: 10));
      pending.followRedirects = false;
      pending.headers.set(HttpHeaders.acceptHeader, 'application/json');
      if (bearer != null)
        pending.headers.set(HttpHeaders.authorizationHeader, 'Bearer $bearer');
      if (body != null) {
        pending.headers.contentType = ContentType.json;
        pending.add(utf8.encode(jsonEncode(body)));
      }
      final response = await pending.close().timeout(wait);
      final bytes = await _read(response).timeout(const Duration(seconds: 15));
      dynamic data;
      if (bytes.isNotEmpty) {
        try {
          data = jsonDecode(utf8.decode(bytes));
        } on FormatException {
          throw ApiError(
            response.statusCode,
            'INVALID_RESPONSE',
            'Máy chủ trả về dữ liệu không hợp lệ.',
          );
        }
      }
      if (response.statusCode < 200 || response.statusCode >= 300) {
        final error = data is Map ? data['error'] : null;
        throw ApiError(
          response.statusCode,
          error is Map ? '${error['code'] ?? 'API_ERROR'}' : 'API_ERROR',
          error is Map
              ? '${error['message'] ?? 'Yêu cầu không thành công.'}'
              : 'Yêu cầu không thành công (${response.statusCode}).',
        );
      }
      _sameSession(bearer);
      return data;
    } on ApiError {
      rethrow;
    } on HandshakeException {
      throw const ApiError(
        0,
        'TLS_ERROR',
        'Không xác minh được chứng chỉ máy chủ. Kiểm tra CA và địa chỉ HTTPS.',
      );
    } on TimeoutException {
      pending?.abort();
      throw const ApiError(
        0,
        'TIMEOUT',
        'Máy chủ phản hồi quá lâu. Vui lòng thử lại.',
      );
    } on IOException {
      throw const ApiError(
        0,
        'NETWORK_ERROR',
        'Không kết nối được máy chủ. Kiểm tra địa chỉ và kết nối mạng.',
      );
    }
  }

  void _sameSession(String? bearer) {
    if (token != bearer)
      throw const ApiError(
        0,
        'SESSION_CHANGED',
        'Tài khoản đã thay đổi; phản hồi cũ đã được bỏ.',
      );
  }

  @override
  Future<Json> uploadKnowledge(
    Map<String, String> fields,
    Uint8List bytes,
    String media,
  ) async {
    if (bytes.isEmpty ||
        bytes.length > 10 * 1024 * 1024 ||
        !{'text/plain', 'application/pdf'}.contains(media) ||
        fields.keys.any(
          (key) =>
              !{'title', 'publisher', 'version', 'sourceUrl'}.contains(key),
        ) ||
        fields.values.any((v) => v.length > 2000)) {
      throw const ApiError(
        400,
        'INVALID_DOCUMENT',
        'Chọn PDF/TXT UTF-8, tối đa 10 MiB.',
      );
    }
    final bearer = token;
    final random = Random.secure();
    final boundary =
        'family-health-${List.generate(24, (_) => random.nextInt(256).toRadixString(16).padLeft(2, '0')).join()}';
    final payload = BytesBuilder(copy: false);
    for (final entry in fields.entries) {
      payload.add(
        utf8.encode(
          '--$boundary\r\nContent-Disposition: form-data; name="${entry.key}"\r\n\r\n${entry.value}\r\n',
        ),
      );
    }
    payload.add(
      utf8.encode(
        '--$boundary\r\nContent-Disposition: form-data; name="file"; filename="upload.${media == 'application/pdf' ? 'pdf' : 'txt'}"\r\nContent-Type: $media\r\n\r\n',
      ),
    );
    payload.add(bytes);
    payload.add(utf8.encode('\r\n--$boundary--\r\n'));
    HttpClientRequest? request;
    try {
      request = await _client
          .postUrl(base.replace(path: '/api/knowledge/documents'))
          .timeout(const Duration(seconds: 10));
      request.followRedirects = false;
      request.headers.set(
        HttpHeaders.contentTypeHeader,
        'multipart/form-data; boundary=$boundary',
      );
      request.headers.set(HttpHeaders.acceptHeader, 'application/json');
      if (bearer != null)
        request.headers.set(HttpHeaders.authorizationHeader, 'Bearer $bearer');
      request.contentLength = payload.length;
      request.add(payload.takeBytes());
      final response = await request.close().timeout(
        const Duration(seconds: 30),
      );
      final data = await _read(response).timeout(const Duration(seconds: 15));
      _sameSession(bearer);
      return object(_jsonResponse(response.statusCode, data));
    } on TimeoutException {
      request?.abort();
      throw const ApiError(
        0,
        'TIMEOUT',
        'Tải tài liệu quá thời gian. Kiểm tra danh sách trước khi thử lại.',
      );
    } on HandshakeException {
      throw const ApiError(
        0,
        'TLS_ERROR',
        'Không xác minh được chứng chỉ máy chủ.',
      );
    } on IOException {
      throw const ApiError(0, 'NETWORK_ERROR', 'Không kết nối được máy chủ.');
    }
  }

  dynamic _jsonResponse(int status, Uint8List bytes) {
    dynamic data;
    try {
      data = bytes.isEmpty ? null : jsonDecode(utf8.decode(bytes));
    } on FormatException {
      throw ApiError(
        status,
        'INVALID_RESPONSE',
        'Máy chủ trả về dữ liệu không hợp lệ.',
      );
    }
    if (status < 200 || status >= 300) {
      final error = data is Map ? data['error'] : null;
      throw ApiError(
        status,
        error is Map ? '${error['code'] ?? 'API_ERROR'}' : 'API_ERROR',
        error is Map
            ? '${error['message'] ?? 'Yêu cầu không thành công.'}'
            : 'Yêu cầu không thành công ($status).',
      );
    }
    return data;
  }

  @override
  Future<Uint8List> previewPage(String document, int page) async {
    if (!RegExp(r'^[a-fA-F0-9-]{36}$').hasMatch(document) ||
        page < 1 ||
        page > 200)
      throw ArgumentError('Invalid document/page');
    final bearer = token;
    HttpClientRequest? request;
    try {
      request = await _client
          .getUrl(
            base.replace(
              path: '/api/knowledge/documents/$document/preview/pages/$page',
            ),
          )
          .timeout(const Duration(seconds: 10));
      request.followRedirects = false;
      if (bearer != null)
        request.headers.set(HttpHeaders.authorizationHeader, 'Bearer $bearer');
      final response = await request.close().timeout(
        const Duration(seconds: 25),
      );
      final bytes = await _read(
        response,
        maxBytes: 10 * 1024 * 1024,
      ).timeout(const Duration(seconds: 20));
      _sameSession(bearer);
      if (response.statusCode != 200) _jsonResponse(response.statusCode, bytes);
      const magic = [137, 80, 78, 71, 13, 10, 26, 10];
      if (response.headers.contentType?.mimeType != 'image/png' ||
          bytes.length < 8 ||
          List.generate(8, (i) => bytes[i] == magic[i]).contains(false)) {
        throw const ApiError(0, 'INVALID_IMAGE', 'Ảnh trang PDF không hợp lệ.');
      }
      return bytes;
    } on TimeoutException {
      request?.abort();
      throw const ApiError(0, 'TIMEOUT', 'Xem trang PDF quá thời gian.');
    } on HandshakeException {
      throw const ApiError(
        0,
        'TLS_ERROR',
        'Không xác minh được chứng chỉ máy chủ.',
      );
    } on IOException {
      throw const ApiError(0, 'NETWORK_ERROR', 'Không kết nối được máy chủ.');
    }
  }

  Future<Uint8List> _read(
    HttpClientResponse response, {
    int maxBytes = 4 * 1024 * 1024,
  }) async {
    final bytes = BytesBuilder(copy: false);
    await for (final part in response) {
      if (bytes.length + part.length > maxBytes)
        throw const ApiError(
          0,
          'RESPONSE_TOO_LARGE',
          'Dữ liệu quá lớn. Hãy thu hẹp khoảng tra cứu.',
        );
      bytes.add(part);
    }
    return bytes.takeBytes();
  }

  @override
  Stream<Json> monitor(String profile) async* {
    final bearer = token;
    if (bearer == null)
      throw const ApiError(401, 'UNAUTHORIZED', 'Phiên đăng nhập đã kết thúc.');
    final uri = base.replace(
      scheme: base.scheme == 'https' ? 'wss' : 'ws',
      path: '/ws/profiles/$profile',
    );
    WebSocket? socket;
    try {
      socket = await WebSocket.connect(
        uri.toString(),
        headers: {'Authorization': 'Bearer $bearer'},
        customClient: _client,
      ).timeout(const Duration(seconds: 12));
      _sockets.add(socket);
      socket.pingInterval = const Duration(seconds: 20);
      await for (final value in socket) {
        if (value is! String || value.length > 65536)
          throw const ApiError(
            0,
            'INVALID_STREAM',
            'Dữ liệu realtime không hợp lệ.',
          );
        final frame = jsonDecode(value);
        if (frame is Map<String, dynamic> &&
            frame['type'] == 'monitoring' &&
            frame['profile_id'] == profile &&
            frame['data'] is Map)
          yield Json.from(frame['data'] as Map);
      }
      if (socket.closeCode == 4401)
        throw const ApiError(
          401,
          'UNAUTHORIZED',
          'Phiên đăng nhập đã kết thúc.',
        );
      if (socket.closeCode == 4403)
        throw const ApiError(
          403,
          'FORBIDDEN',
          'Quyền xem hồ sơ đã bị thu hồi.',
        );
      throw const ApiError(0, 'STREAM_CLOSED', 'Kết nối realtime đã ngắt.');
    } on ApiError {
      rethrow;
    } on Exception {
      throw const ApiError(
        0,
        'STREAM_UNAVAILABLE',
        'Không kết nối được realtime.',
      );
    } finally {
      if (socket != null) {
        // Stop heartbeat timers before cancelling an active stream. Dart's
        // closing handshake can otherwise keep them alive after the reader ends.
        socket.pingInterval = null;
        _sockets.remove(socket);
        await socket.close();
      }
    }
  }

  @override
  void closeStreams() {
    for (final socket in _sockets.toList()) {
      socket.pingInterval = null;
      unawaited(socket.close());
    }
    _sockets.clear();
  }

  @override
  void dispose() {
    closeStreams();
    _client.close(force: true);
  }
}

Json object(dynamic value) =>
    value is Map ? Json.from(value) : <String, dynamic>{};
List<Json> objects(dynamic value) =>
    value is List ? value.map(object).toList() : <Json>[];
