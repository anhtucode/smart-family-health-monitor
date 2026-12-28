"""Exercise Flutter's history UI with real local HTTPS, PostgreSQL and synthetic MQTT."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import local_backend as backend
import local_database as database
import local_mqtt as mqtt
from live_ai_check import request, user
from live_iot_check import provision, publish, until, remove_credentials

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / '.runtime/local-stack'


def sources():
    paths = [Path(__file__).resolve(), ROOT / 'client/live/history_test.dart',
             ROOT / 'client/tool/enrollment_qr.dart', ROOT / 'client/live/device_claim_test.dart',
             ROOT / 'client/pubspec.lock', *sorted((ROOT / 'client/lib').rglob('*.dart'))]
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def main(native=False):
    artifact = json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))
    if not artifact.get('mqtt_enabled') or not mqtt.current() or not backend.health():
        raise RuntimeError('Start the local stack first')
    fingerprint = sources()
    run = uuid.uuid4().hex
    export = PRIVATE / ('history-device-' + run + '.json')
    qr = Path(str(export) + '.claim.png')
    account = device = connection = rule = None
    assigned = False
    native_proof = None
    try:
        account = user()
        token = account['token']
        profile = request('POST', '/api/profiles', token, {'fullName': 'Kiểm thử biểu đồ tổng hợp'}, expected=201)['profile_id']
        path = '/api/profiles/' + profile
        # Synthetic trigger for this fixture only, never an application default.
        settings = dict(metric='HEART_RATE', maxValue=65, durationSeconds=0, enabled=True)
        rule = request('POST', path + '/alert-rules', token, settings, expected=201)
        device = provision(export)
        dev = str(uuid.UUID(device['device_id']))
        qr_log = PRIVATE / ('qr-widget-' + run + '.log')
        with qr_log.open('xb') as stream:
            generated = subprocess.run(
                ['powershell.exe', '-NoProfile', '-File', str(ROOT / 'scripts/dart.ps1'),
                 'tool/enrollment_qr.dart', str(export)], cwd=ROOT / 'client',
                stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
            if generated.returncode or not qr.is_file():
                raise RuntimeError('QR generation failed. Inspect private ' + qr_log.name)
            try:
                linked = subprocess.run(
                    ['powershell.exe', '-NoProfile', '-File', str(ROOT / 'scripts/flutter.ps1'),
                     'test', '--no-pub', '--reporter', 'expanded', 'live/device_claim_test.dart'],
                    cwd=ROOT / 'client', env=dict(os.environ, FH_HISTORY_PROFILE=profile,
                    FH_HISTORY_BEARER=token, FH_QR_PATH=str(qr), FH_QR_SERIAL=device['serial_number']),
                    stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                    timeout=360, creationflags=subprocess.CREATE_NO_WINDOW)
            finally:
                assignment = request('GET', path + '/device-management', token)
                assigned = assignment.get('assigned') and assignment.get('device_id') == dev
        if linked.returncode or not assigned or b'+1: All tests passed!' not in qr_log.read_bytes():
            raise RuntimeError('QR claim or assignment failed. Inspect private ' + qr_log.name)
        request('POST', '/api/devices/claim', token, {'token': device['enrollment_token']}, expected=409)
        qr.unlink()
        print('PASS local PNG QR generation, Flutter cancellation, claim, assignment and rejected replay', flush=True)
        mqtt.enroll(export)
        time.sleep(.5)
        connection = mqtt.mqtt_connect(dev, device['mqtt_password'])
        cid = str(uuid.uuid4())

        def send(topic, **fields):
            publish(connection, 'devices/' + dev + '/' + topic, dict(schema_version=1, device_id=dev, **fields))

        def now():
            return datetime.now(timezone.utc).isoformat()

        def status(state):
            send('status', connection_id=cid, connection_state=state, occurred_at=now(),
                 firmware_version='SYNTHETIC-HISTORY-UI')

        def command(kind):
            result = request('POST', path + '/monitoring/' + kind, token, expected=202)
            send('events', command_id=result['command_id'], assignment_id=result['assignment_id'],
                 session_id=result['requested_session_id'], accepted=True, occurred_at=now())
            until(lambda: request('GET', '/api/monitoring/commands/' + result['command_id'], token),
                  lambda value: value['state'] == 'ACKNOWLEDGED')
            return result

        status('ONLINE')
        until(lambda: request('GET', path + '/monitoring', token), lambda v: v['connection_state'] == 'ONLINE')
        start = command('start')
        # One shared instant deliberately exercises the ID tie-breaker across page 1/2.
        stamp = now()
        for i in range(52):
            send('telemetry/measurements', assignment_id=start['assignment_id'],
                 session_id=start['requested_session_id'], message_id='HISTORY-' + run + '-' + str(i),
                 sequence_no=i, measured_at=stamp, heart_rate=70 + 10 * (i % 2), spo2=96 + 2 * (i % 2),
                 quality='VALID' if i < 50 else 'UNCERTAIN', contact_detected=True)
        config = database.load()

        def sql(statement):
            return database.sql(config, statement, 'family_health', app=True)

        sid = str(uuid.UUID(start['requested_session_id']))
        until(lambda: sql(f"SELECT count(*) FROM health_measurements WHERE session_id='{sid}'::uuid;"),
              lambda n: n == '52')
        command('stop')
        status('OFFLINE')
        connection.sendall(b'\xe0\x00')
        connection.close()
        connection = None
        print('PASS 52 synthetic measurements persisted via MQTT with tied timestamps', flush=True)
        alerts = request('GET', path + '/alerts', token)['items']
        if len(alerts) != 1 or alerts[0]['clear_reason'] != 'DATA_UNAVAILABLE':
            raise RuntimeError('Expected one event closed by uncertain samples')

        log = PRIVATE / ('history-widget-' + run + '.log')
        if native:
            from windows_history_driver import run as run_native
            native_proof = run_native(profile, token, artifact['sha256'])
        else:
            with log.open('wb') as stream:
                result = subprocess.run(
                    ['powershell.exe', '-NoProfile', '-File', str(ROOT / 'scripts/flutter.ps1'),
                     'test', '--no-pub', '--reporter', 'expanded', 'live/history_test.dart'],
                    cwd=ROOT / 'client', env=dict(os.environ, FH_HISTORY_PROFILE=profile, FH_HISTORY_BEARER=token),
                    stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, timeout=360,
                    creationflags=subprocess.CREATE_NO_WINDOW)
        if not native and (result.returncode or b'+1: All tests passed!' not in log.read_bytes()):
            raise RuntimeError('Live Flutter test failed. Inspect private ' + log.name)
        print('PASS Flutter history summary, buckets, cursor in both directions and seven-day filter', flush=True)
        notifications = request('GET', '/api/notifications', token)['items']
        if len(notifications) != 1 or notifications[0]['alert_id'] != alerts[0]['alert_id'] or not all(
                notifications[0][k] for k in ('read_at', 'acknowledged_at')):
            raise RuntimeError('Flutter in-app acknowledgement was not persisted for the event')
        print('PASS Flutter alert detail, in-app read and acknowledgement persisted', flush=True)
    finally:
        errors = []
        if connection:
            try:
                status('OFFLINE')
            except Exception:
                pass
            connection.close()
        if assigned:
            try:
                until(lambda: request('GET', path + '/monitoring', token),
                      lambda v: not v.get('session') or v['session']['state'] != 'ACTIVE', seconds=45)
                request('DELETE', '/api/devices/' + dev + '/assignment', token, expected=204)
            except Exception:
                errors.append('assignment')
        if rule:
            try:
                updated = request('PUT', path + '/alert-rules/' + rule['rule_id'], token,
                                  dict(settings, enabled=False, version=rule['version']))
                if updated['enabled'] or updated['version'] != rule['version'] + 1:
                    errors.append('rule version')
            except Exception:
                errors.append('disable rule')
        if account:
            try:
                request('POST', '/api/auth/logout', account['token'], expected=204)
            except Exception:
                errors.append('logout')
        if device and dev in mqtt.settings()['accounts']:
            remove_credentials([dev])
        qr.unlink(missing_ok=True)
        export.unlink(missing_ok=True)
        if errors:
            raise RuntimeError('History fixture cleanup failed for ' + ', '.join(errors))
    uid = str(uuid.UUID(account['id']))
    if sql(f"SELECT count(*) FROM auth_sessions WHERE user_id='{uid}'::uuid AND revoked_at IS NULL AND expires_at>now();") != '0':
        raise RuntimeError('Synthetic session still active')
    if dev in mqtt.settings()['accounts'] or sql(f"SELECT count(*) FROM device_assignments WHERE device_id='{dev}'::uuid AND ended_at IS NULL;") != '0':
        raise RuntimeError('Synthetic device cleanup incomplete')
    if artifact != json.loads(backend.ARTIFACT.read_text(encoding='utf-8')) or sources() != fingerprint:
        raise RuntimeError('Runtime or Flutter sources changed during verification')
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), backend_jar_sha256=artifact['sha256'],
                  source_files=fingerprint, actual_flutter_widget_https_postgresql_mqtt=True,
                  observed=52, valid=50, tied_timestamps=True, page_sizes=[50,2,50],
                  average_heart_rate=75, average_spo2=97, seven_day_filter=True,
                  alert_detail_and_clear_reason=True, in_app_read_acknowledged=True,
                  actual_qr_png_generated_decoded_claimed=True, actual_claim_replay_http_409=True,
                  actual_flutter_assignment_verified=True, native_image_picker_verified=False,
                  synthetic_rule_created_and_disabled=True, actual_push=False,
                  synthetic_session_device_and_broker_cleanup_verified=True, native_build=False,
                  physical_device=False, synthetic_data_only=True, complete_system=False)
    if native:
        report.update(native_build=True, actual_flutter_widget_https_postgresql_mqtt=False,
                      native_windows_https_postgresql_mqtt=True, native_windows=native_proof)
    target = 'windows-history-verification.json' if native else 'local-history-verification.json'
    (ROOT / 'output' / target).write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print('PASS synthetic session, assignment and broker cleanup')


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['--native']):
        raise SystemExit('Use no arguments or --native')
    main(native='--native' in sys.argv)
