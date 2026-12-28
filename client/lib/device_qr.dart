import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:file_selector/file_selector.dart';
import 'package:flutter/foundation.dart';
import 'package:zxing2/qrcode.dart';

import 'api.dart';
import 'device_code.dart';

const _maxBytes = 8 * 1024 * 1024;
const _badQr = ApiError(
  400,
  'INVALID_DEVICE_QR',
  'Không đọc được mã nhận thiết bị. Hãy chọn ảnh rõ nét chứa mã QR được cấp cho thiết bị.',
);

Future<Uint8List?> chooseDeviceImage() async {
  final file = await openFile(
    acceptedTypeGroups: const [
      XTypeGroup(
        label: 'Ảnh QR',
        extensions: ['png', 'jpg', 'jpeg'],
        mimeTypes: ['image/png', 'image/jpeg'],
      ),
    ],
  );
  if (file == null) return null;
  if (await file.length() > _maxBytes)
    throw const ApiError(400, 'IMAGE_LIMIT', 'Vui lòng chọn ảnh tối đa 8 MiB.');
  return file.readAsBytes();
}

String? _decode((int, int, Uint8List) input) {
  final (width, height, rgba) = input;
  // Raw RGBA is premultiplied. Composite transparent backgrounds onto white.
  final rgb = Int32List(width * height);
  for (var i = 0; i < rgb.length; i++) {
    final k = 4 * i;
    final white = 255 - rgba[k + 3];
    rgb[i] =
        ((rgba[k] + white) << 16) |
        ((rgba[k + 1] + white) << 8) |
        (rgba[k + 2] + white);
  }
  final bitmap = BinaryBitmap(
    HybridBinarizer(RGBLuminanceSource(width, height, rgb)),
  );
  return qrEnrollmentToken(QRCodeReader().decode(bitmap).text);
}

Future<String> readDeviceImage(Uint8List bytes) async {
  if (bytes.length < 8 || bytes.length > _maxBytes) throw _badQr;
  final png = listEquals(bytes.sublist(0, 8), [
    137,
    80,
    78,
    71,
    13,
    10,
    26,
    10,
  ]);
  if (!png && !(bytes[0] == 255 && bytes[1] == 216 && bytes[2] == 255))
    throw _badQr;
  ui.ImmutableBuffer? buffer;
  ui.ImageDescriptor? descriptor;
  ui.Codec? codec;
  ui.Image? image;
  try {
    buffer = await ui.ImmutableBuffer.fromUint8List(bytes);
    descriptor = await ui.ImageDescriptor.encoded(buffer);
    if (descriptor.width * descriptor.height > 24000000 ||
        math.min(descriptor.width, descriptor.height) < 64)
      throw _badQr;
    final ratio = math.min(
      1.0,
      1600 / math.max(descriptor.width, descriptor.height),
    );
    codec = await descriptor.instantiateCodec(
      targetWidth: (descriptor.width * ratio).round(),
      targetHeight: (descriptor.height * ratio).round(),
    );
    if (codec.frameCount != 1) throw _badQr;
    image = (await codec.getNextFrame()).image;
    final pixels = await image.toByteData(format: ui.ImageByteFormat.rawRgba);
    if (pixels == null) throw _badQr;
    final code = await compute(_decode, (
      image.width,
      image.height,
      Uint8List.sublistView(pixels),
    ));
    if (code == null) throw _badQr;
    return code;
  } catch (_) {
    throw _badQr;
  } finally {
    image?.dispose();
    codec?.dispose();
    descriptor?.dispose();
    buffer?.dispose();
  }
}
