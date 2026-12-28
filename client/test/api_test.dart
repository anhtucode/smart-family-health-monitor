import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:family_health/api.dart';

void main() {
  test('Multipart upload preserves UTF-8 fields and binary preview never redirects', () async {
    const document = '30000000-0000-0000-0000-000000000001';
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final api = NativeHealthApi(
      Uri.parse('http://localhost:${server.port}'),
      allowLocalHttp: true,
    )..token = 'synthetic';
    final paths = <String>[];
    final png = base64Decode(
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aRZsAAAAASUVORK5CYII=',
    );
    server.listen((request) async {
      paths.add(request.uri.path);
      expect(
        request.headers.value(HttpHeaders.authorizationHeader),
        'Bearer synthetic',
      );
      if (request.method == 'POST') {
        expect(request.headers.contentType?.mimeType, 'multipart/form-data');
        final body = await utf8.decoder.bind(request).join();
        expect(body, contains('name="title"\r\n\r\nNguồn tiếng Việt'));
        expect(body, contains('filename="upload.txt"'));
        expect(body, contains('Nội dung đo PPG.'));
        request.response.headers.contentType = ContentType.json;
        request.response.write(jsonEncode({'document_id': document}));
      } else if (request.uri.path.endsWith('/2')) {
        request.response.headers.contentType = ContentType('image', 'png');
        request.response.add(png);
      } else {
        request.response.statusCode = 302;
        request.response.headers.set(
          HttpHeaders.locationHeader,
          '/api/private',
        );
      }
      await request.response.close();
    });
    try {
      final result = await api.uploadKnowledge(
        {'title': 'Nguồn tiếng Việt', 'publisher': 'Publisher', 'version': '1'},
        Uint8List.fromList(utf8.encode('Nội dung đo PPG.')),
        'text/plain',
      );
      expect(result['document_id'], document);
      expect(await api.previewPage(document, 2), png);
      await expectLater(
        api.previewPage(document, 1),
        throwsA(isA<ApiError>().having((e) => e.status, 'status', 302)),
      );
      expect(paths.where((p) => p == '/api/private'), isEmpty);
    } finally {
      api.dispose();
      await server.close(force: true);
    }
  });
  test('A request captures its bearer and discards results after an account switch', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final api = NativeHealthApi(
      Uri.parse('http://localhost:${server.port}'),
      allowLocalHttp: true,
    )..token = 'account-a';
    String? bearer;
    server.listen((request) async {
      bearer = request.headers.value(HttpHeaders.authorizationHeader);
      request.response.headers.contentType = ContentType.json;
      request.response.write(jsonEncode({'private': 'account A'}));
      await request.response.close();
    });
    try {
      final pending = api.request('GET', '/api/private');
      api.token = 'account-b';
      await expectLater(
        pending,
        throwsA(
          isA<ApiError>().having((e) => e.code, 'code', 'SESSION_CHANGED'),
        ),
      );
      expect(bearer, 'Bearer account-a');
    } finally {
      api.dispose();
      await server.close(force: true);
    }
  });
  test('HTTPS is required outside an explicit loopback development mode', () {
    expect(
      () => NativeHealthApi(Uri.parse('http://example.test')),
      throwsA(isA<ApiError>()),
    );
    expect(
      () => NativeHealthApi(Uri.parse('http://localhost')),
      throwsA(isA<ApiError>()),
    );
    expect(
      () => NativeHealthApi(Uri.parse('https://user:secret@example.test')),
      throwsA(isA<ApiError>()),
    );
    expect(
      () => NativeHealthApi(Uri.parse('https://example.test/api')),
      throwsA(isA<ApiError>()),
    );
  });
  test(
    'Native REST preserves JSON and bearer but never follows redirects',
    () async {
      final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
      final api = NativeHealthApi(
        Uri.parse('http://localhost:${server.port}'),
        allowLocalHttp: true,
      )..token = 'synthetic-test-token';
      final paths = <String>[];
      String? authorization;
      Json? received;
      server.listen((request) async {
        paths.add(request.uri.path);
        authorization = request.headers.value(HttpHeaders.authorizationHeader);
        if (request.uri.path == '/api/redirect') {
          request.response.statusCode = 302;
          request.response.headers.set(
            HttpHeaders.locationHeader,
            '/api/private',
          );
        } else {
          received = Json.from(
            jsonDecode(await utf8.decoder.bind(request).join()) as Map,
          );
          request.response.headers.contentType = ContentType.json;
          request.response.write(
            jsonEncode({
              'profile_id': 'synthetic',
              'full_name': received!['fullName'],
            }),
          );
        }
        await request.response.close();
      });
      try {
        final result = object(
          await api.request(
            'POST',
            '/api/profiles',
            body: {'fullName': 'Ông Nguyễn'},
          ),
        );
        expect(result['full_name'], 'Ông Nguyễn');
        expect(authorization, 'Bearer synthetic-test-token');
        expect(received, {'fullName': 'Ông Nguyễn'});
        await expectLater(
          api.request('GET', '/api/redirect'),
          throwsA(isA<ApiError>().having((e) => e.status, 'status', 302)),
        );
        expect(paths, ['/api/profiles', '/api/redirect']);
      } finally {
        api.dispose();
        await server.close(force: true);
      }
    },
  );
  test('API errors preserve the server status and safe user message', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final api = NativeHealthApi(
      Uri.parse('http://localhost:${server.port}'),
      allowLocalHttp: true,
    );
    server.listen((request) async {
      request.response.statusCode = 403;
      request.response.headers.contentType = ContentType.json;
      request.response.write(
        jsonEncode({
          'error': {'code': 'FORBIDDEN', 'message': 'Không có quyền.'},
        }),
      );
      await request.response.close();
    });
    try {
      await expectLater(
        api.request('GET', '/api/profiles/id'),
        throwsA(
          isA<ApiError>()
              .having((e) => e.status, 'status', 403)
              .having((e) => e.message, 'message', 'Không có quyền.'),
        ),
      );
    } finally {
      api.dispose();
      await server.close(force: true);
    }
  });
}
