import 'dart:async';

import 'package:flutter/foundation.dart';

import 'api.dart';

class AppSession extends ChangeNotifier {
  final HealthApi api;
  Json? user;
  Timer? _expiry;
  int accessRevision = 0;
  String? accessNotice;
  AppSession(this.api);
  bool get authenticated => user != null && api.token != null;
  Future<void> signIn(String email, String password) async {
    final result = object(
      await api.request(
        'POST',
        '/api/auth/login',
        body: {'email': email.trim(), 'password': password},
      ),
    );
    final token = result['access_token'];
    final expires = DateTime.tryParse('${result['expires_at']}');
    if (token is! String || expires == null || !expires.isAfter(DateTime.now()))
      throw const ApiError(
        0,
        'INVALID_LOGIN',
        'Phản hồi đăng nhập không hợp lệ.',
      );
    api.closeStreams();
    api.token = token;
    accessNotice = null;
    user = object(result['user']);
    _expiry?.cancel();
    _expiry = Timer(expires.difference(DateTime.now()), invalidate);
    notifyListeners();
  }

  Future<void> register(String name, String email, String password) async {
    await api.request(
      'POST',
      '/api/auth/register',
      body: {
        'displayName': name.trim(),
        'email': email.trim(),
        'password': password,
      },
    );
    await signIn(email, password);
  }

  Future<dynamic> call(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
  }) async {
    final bearer = api.token;
    try {
      final result = await api.request(method, path, body: body, query: query);
      if (api.token != bearer)
        throw const ApiError(
          0,
          'SESSION_CHANGED',
          'Tài khoản đã thay đổi; phản hồi cũ đã được bỏ.',
        );
      return result;
    } on ApiError catch (e) {
      if (api.token != bearer) rethrow;
      if (e.status == 401) invalidate();
      if (e.status == 403 &&
          RegExp(
            r'^/api/profiles/[^/]+/(measurements|statistics|ppg|alerts|permissions)(/|$)',
          ).hasMatch(path))
        healthPermissionRevoked(e.message);
      rethrow;
    }
  }

  Future<Json> uploadKnowledge(
    Map<String, String> fields,
    Uint8List bytes,
    String media,
  ) async {
    final bearer = api.token;
    try {
      final result = await api.uploadKnowledge(fields, bytes, media);
      if (api.token != bearer)
        throw const ApiError(0, 'SESSION_CHANGED', 'Tài khoản đã thay đổi.');
      return result;
    } on ApiError catch (e) {
      if (api.token == bearer) {
        if (e.status == 401) invalidate();
        if (e.status == 403) knowledgePermissionRevoked(e.message);
      }
      rethrow;
    }
  }

  Future<Uint8List> previewPage(String document, int page) async {
    final bearer = api.token;
    try {
      final result = await api.previewPage(document, page);
      if (api.token != bearer)
        throw const ApiError(0, 'SESSION_CHANGED', 'Tài khoản đã thay đổi.');
      return result;
    } on ApiError catch (e) {
      if (api.token == bearer && e.status == 401) invalidate();
      rethrow;
    }
  }

  void knowledgePermissionRevoked(String message) {
    if (user != null) user = {...user!, 'knowledge_admin': false};
    healthPermissionRevoked(message);
  }

  Future<void> refreshUser() async {
    final oldAdmin = user?['knowledge_admin'] == true;
    final result = object(await call('GET', '/api/auth/me'));
    if (result['user_id'] == null || result['user_id'] != user?['user_id'])
      throw const ApiError(
        0,
        'INVALID_RESPONSE',
        'Thông tin tài khoản không khớp phiên hiện tại.',
      );
    user = result;
    if (oldAdmin && result['knowledge_admin'] != true) {
      knowledgePermissionRevoked('Quyền quản trị tài liệu đã bị thu hồi.');
    } else {
      notifyListeners();
    }
  }

  void healthPermissionRevoked(String message) {
    api.closeStreams();
    accessNotice = message;
    accessRevision++;
    notifyListeners();
  }

  void dismissNotice() {
    accessNotice = null;
    notifyListeners();
  }

  Future<void> updateName(String name) async {
    await call('PATCH', '/api/auth/me', body: {'displayName': name});
    user = object(await call('GET', '/api/auth/me'));
    notifyListeners();
  }

  void invalidate() {
    api.closeStreams();
    api.token = null;
    user = null;
    accessNotice = null;
    _expiry?.cancel();
    notifyListeners();
  }

  Future<void> logout() async {
    try {
      await call('POST', '/api/auth/logout');
    } finally {
      invalidate();
    }
  }

  @override
  void dispose() {
    _expiry?.cancel();
    api.dispose();
    super.dispose();
  }
}
