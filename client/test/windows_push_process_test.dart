import 'dart:io';

import 'package:family_health/windows_push.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final helper = Platform.environment['FH_WINDOWS_PUSH_HELPER'];
  test(
    'Real Windows helper probes and denies token before authorization',
    () async {
      final process = WindowsPushProcess(
        helper!,
        '11111111-1111-4111-8111-111111111111',
      );
      try {
        expect(await process.request('probe'), {'supported': true});
        expect(await process.request('token'), isNull);
        expect(await process.request('suspend'), true);
        await expectLater(process.request('unknown'), throwsStateError);
      } finally {
        await process.dispose();
      }
    },
    skip: helper == null || !Platform.isWindows
        ? 'Requires the built native helper'
        : false,
  );
}
