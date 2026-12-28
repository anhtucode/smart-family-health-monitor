"""Run the Flutter monitoring screens with one local Java simulator. No physical data."""
import hashlib
import json
import os
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import local_backend as backend
import local_database as database
import local_mqtt as mqtt
from live_ai_check import request
from live_iot_check import java, provision, remove_credentials, until, user

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / '.runtime/local-stack'
STAGES = ('live', 'stopped', 'history', 'ppg')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    paths = [Path(__file__).resolve(), ROOT / 'tools/live_iot_check.py',
             ROOT / 'client/live/monitoring_test.dart', ROOT / 'client/pubspec.lock',
             *sorted((ROOT / 'client/lib').rglob('*.dart'))]
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in paths}


def main():
    artifact = json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))
    if not artifact.get('mqtt_enabled') or not mqtt.current() or not backend.health():
        raise RuntimeError('Start the local stack first')
    fingerprint = sources()
    config = database.load()
    run = uuid.uuid4().hex
    folder = PRIVATE / ('monitor-' + run)
    folder.mkdir()
    export = folder / 'operator.json'
    account = dev = child = None
    assigned = False

    def sql(statement):
        return database.sql(config, statement, 'family_health', app=True)

    def status():
        return request('GET', path + '/monitoring', token)

    try:
        account = user()
        token = account['token']
        uid = str(uuid.UUID(account['id']))
        profile = request('POST', '/api/profiles', token, {'fullName': 'Hồ sơ mô phỏng'}, expected=201)['profile_id']
        path = '/api/profiles/' + profile
        device = provision(export)
        dev = str(uuid.UUID(device['device_id']))
        request('POST', '/api/devices/claim', token, {'token': device['enrollment_token']})
        request('POST', '/api/devices/' + dev + '/assignments', token, {'profileId': profile}, expected=201)
        assigned = True
        mqtt.enroll(export)
        time.sleep(.6)
        args = [str(java()), '-Xms32m', '-Xmx128m', '-Dloader.main=vn.familyhealth.simulator.DeviceSimulator',
                '-cp', str(ROOT / artifact['path']), 'org.springframework.boot.loader.launch.PropertiesLauncher', str(export)]
        with (folder / 'simulator.log').open('xb') as log:
            child = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                     stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        until(status, lambda m: m.get('firmware_version') == 'SIMULATOR-SYNTHETIC-1' and m['connection_state'] == 'ONLINE')
        print('PASS local simulator online over MQTT/TLS', flush=True)
        with (folder / 'flutter.log').open('xb') as log:
            result = subprocess.run(
                ['powershell.exe', '-NoProfile', '-File', str(ROOT / 'scripts/flutter.ps1'),
                 'test', '--no-pub', '--reporter', 'expanded', 'live/monitoring_test.dart'],
                cwd=ROOT / 'client', env=dict(os.environ, FH_MONITOR_PROFILE=profile,
                FH_MONITOR_TOKEN=token, FH_MONITOR_RUN=run), stdin=subprocess.DEVNULL, stdout=log,
                stderr=subprocess.STDOUT, timeout=320, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode or b'+1: All tests passed!' not in (folder / 'flutter.log').read_bytes():
            raise RuntimeError('Inspect private ' + folder.name + '/flutter.log')
        if status().get('assigned') is not False:
            raise RuntimeError('Flutter did not end the fixture assignment')
        assigned = False
        print('PASS Flutter START, consecutive WSS values, STOP, history, RED/IR and unassignment', flush=True)
        condition = f"a.device_id='{dev}'::uuid AND a.profile_id='{uuid.UUID(profile)}'::uuid AND a.ended_at IS NOT NULL"
        commands = sql(f"""SELECT string_agg(c.command_type || '-' || c.state, ',' ORDER BY c.requested_at)
            FROM monitoring_commands c JOIN device_assignments a USING(assignment_id) WHERE {condition};""")
        if commands != 'START-ACKNOWLEDGED,STOP-ACKNOWLEDGED':
            raise RuntimeError('Missing START/STOP confirmation')
        sid = str(uuid.UUID(sql(f"""SELECT s.session_id FROM monitoring_sessions s
            JOIN device_assignments a USING(assignment_id) WHERE {condition} AND s.state='COMPLETED';""")))
        samples = int(sql(f"SELECT count(*) FROM health_measurements WHERE session_id='{sid}' AND quality='VALID';"))
        raw = int(sql(f"""SELECT coalesce(sum(c.sample_count),0) FROM ppg_chunks c JOIN ppg_recordings r
            USING(recording_id) WHERE r.session_id='{sid}' AND c.storage_state='STORED';"""))
        if samples < 6 or not raw:
            raise RuntimeError('PostgreSQL data missing after unassignment')
        print(f'PASS both ACKs and completed session with {samples} measurements and {raw} RED/IR pairs', flush=True)
    finally:
        errors = []
        if child and child.poll() is None:
            try:
                child.terminate()
                child.wait(timeout=15)
            except Exception:
                errors.append('simulator')
        if assigned:
            try:
                current = until(status, lambda m: not m.get('assigned') or (
                    m.get('connection_state') != 'ONLINE' and not m.get('pending_command')
                    and (m.get('session') or {}).get('state') != 'ACTIVE'), seconds=55)
                if current.get('assigned'):
                    request('DELETE', '/api/devices/' + dev + '/assignment', token, expected=204)
            except Exception:
                errors.append('assignment')
        if account:
            try:
                request('POST', '/api/auth/logout', account['token'], expected=204)
            except Exception:
                errors.append('logout')
        try:
            if dev and dev in mqtt.settings()['accounts']:
                remove_credentials([dev])
        finally:
            export.unlink(missing_ok=True)
        if errors:
            raise RuntimeError('Fixture cleanup failed for ' + ', '.join(errors))
    audit = sql(f"""SELECT
      (SELECT count(*) FROM auth_sessions WHERE user_id='{uid}' AND revoked_at IS NULL AND expires_at>now()),
      (SELECT count(*) FROM device_assignments WHERE device_id='{dev}' AND ended_at IS NULL),
      (SELECT count(*) FROM monitoring_sessions s JOIN device_assignments a USING(assignment_id)
       WHERE a.device_id='{dev}' AND s.state='ACTIVE');""")
    if audit != '0|0|0' or dev in mqtt.settings()['accounts']:
        raise RuntimeError('Fixture cleanup incomplete')
    if artifact != json.loads(backend.ARTIFACT.read_text(encoding='utf-8')) or sources() != fingerprint:
        raise RuntimeError('Runtime or source changed during verification')
    out = ROOT / 'output/local-monitoring'
    out.mkdir(exist_ok=True)
    images = {}
    for stage in STAGES:
        png = folder / (stage + '.png')
        if not png.read_bytes().startswith(b'\x89PNG\r\n\x1a\n'):
            raise RuntimeError('Missing screen capture')
        target = out / png.name
        target.write_bytes(png.read_bytes())
        images[target.relative_to(ROOT).as_posix()] = digest(target)
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), backend_jar_sha256=artifact['sha256'],
                  source_files=fingerprint, captures=images, flutter_start_stop_acknowledged=True,
                  flutter_distinct_live_wss_samples_minimum=6, flutter_live_values_cleared_on_stop=True,
                  flutter_history_and_red_ir_verified=True, flutter_unassignment_verified=True,
                  valid_measurements=samples, stored_ppg_pairs=raw, fixture_cleanup_verified=True,
                  native_build=False, physical_device=False, synthetic_data_only=True, complete_system=False)
    (ROOT / 'output/local-monitoring-verification.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print('PASS simulator stopped, account logged out, assignment closed, MQTT credentials removed')


if __name__ == '__main__':
    main()
