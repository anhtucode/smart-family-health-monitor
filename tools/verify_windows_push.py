"""Bind packaged Windows Push code and actual IPC test evidence to this build."""
from datetime import datetime, timezone
import json
import re

import local_backend as backend
import windows_release as win
from verify_client import log
from windows_evidence import verified_windows


def main():
    native = win.OUT/'windows-notifications-preparation.json'
    full_log = win.OUT/'windows-push-client-tests.log'
    ipc_log = win.OUT/'windows-push-process-test.log'
    tests = log(full_log)
    ipc = log(ipc_log)
    passed = re.search(r'\+(\d+): All tests passed!', tests)
    if (not passed or int(passed.group(1)) < 75 or '+1: All tests passed!' not in ipc
        or 'Real Windows helper probes and denies token before authorization' not in ipc):
        raise RuntimeError('Current Windows Push test evidence is missing')
    jar = json.loads(backend.ARTIFACT.read_text())['sha256']
    if verified_windows(jar) != (True, True):
        raise RuntimeError('Packaged Windows forms are not verified for current sources')
    release = json.loads(win.REPORT.read_text())
    helper = win.notification_bundle()
    packaged = win.OUT/release['folder']/'notifications'
    if win.inventory(helper) != win.inventory(packaged):
        raise RuntimeError('Packaged helper differs from tested helper')
    record = json.loads(native.read_text())
    if not record.get('protocol_without_registration_verified'):
        raise RuntimeError('Native non-registration protocol check is missing')
    files = win.sources()
    files.update({p.relative_to(win.ROOT).as_posix(): win.digest(p)
                  for p in sorted((win.CLIENT/'test').glob('*.dart'))})
    if min(p.stat().st_mtime_ns for p in (full_log,ipc_log)) < max(
            (win.ROOT/p).stat().st_mtime_ns for p in files):
        raise RuntimeError('Client test logs are older than the sources')
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), source_files=files,
        client_tests_passed=int(passed.group(1)), actual_flutter_native_helper_ipc_verified=True,
        independent_ipc_tests_passed=1, packaged_helper_matches_tested_helper=True,
        native_windows_forms_https_wss_verified=True, release_folder=release['folder'],
        backend_jar_sha256=jar, native_report_sha256=win.digest(native),
        test_logs={p.name:win.digest(p) for p in (full_log,ipc_log)},
        release_report_sha256=win.digest(win.REPORT), windows_push_enabled=bool(win.windows_push_definitions()),
        wns_channel_requested_during_tests=False, real_cloud_delivery_verified=False,
        cold_toast_activation_verified=False, complete_system=False)
    (win.OUT/'windows-push-integration.json').write_text(json.dumps(report,indent=2)+'\n')
    print('PASS 75 client tests, separate real IPC test, packaged helper and native Windows forms')


if __name__ == '__main__':
    main()
