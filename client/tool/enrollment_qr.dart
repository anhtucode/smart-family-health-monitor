// Operator-only. Run from client/ with a private provisioning JSON path.
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:family_health/device_code.dart';
import 'package:zxing2/qrcode.dart';

// A monochrome PNG with a four-module quiet zone and no metadata.
Uint8List qrPng(String payload) {
  final matrix = Encoder.encode(payload, ErrorCorrectionLevel.q).matrix!;
  const scale = 10, margin = 4;
  final side = (matrix.width + margin * 2) * scale;
  final data = Uint8List((side + 1) * side);
  for (int row = 0; row < side; row++) {
    final y = row ~/ scale - margin;
    for (int col = 0; col < side; col++) {
      final x = col ~/ scale - margin;
      final dark =
          x >= 0 &&
          y >= 0 &&
          x < matrix.width &&
          y < matrix.height &&
          matrix.get(x, y) == 1;
      data[row * (side + 1) + col + 1] = dark ? 0 : 255;
    }
  }
  final png = BytesBuilder()..add([137, 80, 78, 71, 13, 10, 26, 10]);
  Uint8List u32(int value) =>
      (ByteData(4)..setUint32(0, value)).buffer.asUint8List();
  void chunk(String type, List<int> bytes) {
    final content = [...ascii.encode(type), ...bytes];
    var crc = 0xffffffff;
    for (final byte in content) {
      crc ^= byte;
      for (int i = 0; i < 8; i++) {
        crc = (crc >>> 1) ^ ((crc & 1) == 0 ? 0 : 0xedb88320);
      }
    }
    png
      ..add(u32(bytes.length))
      ..add(content)
      ..add(u32(crc ^ 0xffffffff));
  }

  chunk('IHDR', [...u32(side), ...u32(side), 8, 0, 0, 0, 0]);
  chunk('IDAT', zlib.encode(data));
  chunk('IEND', []);
  return png.takeBytes();
}

void main(List<String> args) {
  try {
    if (args.length != 1) throw const FormatException();
    final source = File(File(args.single).resolveSymbolicLinksSync());
    if (!source.path.endsWith('.json') || source.lengthSync() > 65536)
      throw const FormatException();
    final data = jsonDecode(source.readAsStringSync()) as Map<String, dynamic>;
    final token = enrollmentToken(data['enrollment_token'] as String);
    final expiry = DateTime.parse(data['enrollment_expires_at'] as String);
    if (token == null ||
        !expiry.isAfter(DateTime.now()) ||
        token == data['mqtt_password'])
      throw const FormatException();
    final bytes = qrPng('$enrollmentPrefix$token');
    final target = File('${source.path}.claim.png');
    target.createSync(exclusive: true);
    target.writeAsBytesSync(bytes, flush: true);
    stdout.writeln(
      'Created the private .claim.png file next to the provisioning JSON.',
    );
  } catch (_) {
    stderr.writeln(
      'Cannot create device QR. Check the private export, expiry and whether a QR file already exists.',
    );
    exitCode = 1;
  }
}
