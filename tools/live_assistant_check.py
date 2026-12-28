"""Verify Flutter chat and document screens on the local stack with synthetic data only."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
import uuid

import local_ai
import local_backend as backend
import local_database as database
import local_mqtt as mqtt
from live_ai_check import request, user, operator, TEXT, CONFIG
from live_iot_check import provision, publish, until, remove_credentials

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / '.runtime/local-stack'
IMAGES = ('hybrid', 'knowledge', 'source')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    paths = [Path(__file__).resolve(), ROOT / 'tools/live_ai_check.py', ROOT / 'tools/live_iot_check.py',
             ROOT / 'client/live/assistant_test.dart', ROOT / 'client/pubspec.lock',
             *sorted((ROOT / 'client/lib').rglob('*.dart'))]
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in paths}


def stamp(instant):
    return instant.isoformat(timespec='seconds').replace('+00:00', 'Z')


def measurements(folder, token, path):
    """Use a dedicated MQTT identity, closing its assignment before the reader asks."""
    export = folder / 'device.json'
    dev = connection = None
    assigned = False
    try:
        device = provision(export)
        dev = str(uuid.UUID(device['device_id']))
        request('POST', '/api/devices/claim', token, {'token': device['enrollment_token']})
        request('POST', '/api/devices/' + dev + '/assignments', token,
                {'profileId': path.split('/')[-1]}, expected=201)
        assigned = True
        mqtt.enroll(export)
        time.sleep(.6)
        connection = mqtt.mqtt_connect(dev, device['mqtt_password'])
        cid = str(uuid.uuid4())

        def send(channel, **data):
            publish(connection, f'devices/{dev}/{channel}', dict(schema_version=1, device_id=dev, **data))

        def status(state):
            send('status', connection_id=cid, connection_state=state,
                 occurred_at=datetime.now(timezone.utc).isoformat(), firmware_version='SIMULATOR-AI-UI')

        def command(name):
            res = request('POST', path + '/monitoring/' + name, token, expected=202)
            send('events', command_id=res['command_id'], assignment_id=res['assignment_id'],
                 session_id=res['requested_session_id'], occurred_at=datetime.now(timezone.utc).isoformat(), accepted=True)
            until(lambda: request('GET', '/api/monitoring/commands/' + res['command_id'], token),
                  lambda c: c['state'] == 'ACKNOWLEDGED')
            return res

        status('ONLINE')
        until(lambda: request('GET', path + '/monitoring', token), lambda m: m['connection_state'] == 'ONLINE')
        session = command('start')
        begin = datetime.now(timezone.utc) - timedelta(seconds=1)
        rows = [(60,98,'VALID',True), (80,96,'VALID',True), (240,1,'INVALID',True),
                (None,None,'INVALID',False), (120,90,'UNCERTAIN',True), (90,97,'VALID',True), (110,99,'VALID',True)]
        for i, (hr, spo2, quality, contact) in enumerate(rows):
            send('telemetry/measurements', assignment_id=session['assignment_id'],
                 session_id=session['requested_session_id'], sequence_no=i, message_id=str(uuid.uuid4()),
                 measured_at=datetime.now(timezone.utc).isoformat(), heart_rate=hr, spo2=spo2,
                 quality=quality, contact_detected=contact)
        end = datetime.now(timezone.utc) + timedelta(seconds=1)
        bounds = {'profileId': path.split('/')[-1], 'from': stamp(begin), 'to': stamp(end)}
        stats = until(lambda: request('POST', '/api/ai/tools/getHealthStatistics', token, bounds)['data'],
                      lambda r: r['observed_count'] == 7)
        if stats['valid_count'] != 4 or stats['heart_rate_avg'] != 85 or stats['spo2_avg'] != 97.5:
            raise RuntimeError('Backend averages differ from controlled MQTT values')
        command('stop')
        return dev, stamp(begin), stamp(end)
    finally:
        failures = []
        if connection:
            try:
                status('OFFLINE')
            except Exception:
                failures.append('offline')
            connection.close()
        if assigned:
            try:
                until(lambda: request('GET', path + '/monitoring', token),
                      lambda m: not m.get('pending_command') and (m.get('session') or {}).get('state') != 'ACTIVE',
                      seconds=45)
                request('DELETE', f'/api/devices/{dev}/assignment', token, expected=204)
            except Exception:
                failures.append('assignment')
        try:
            if dev and dev in mqtt.settings()['accounts']:
                remove_credentials([dev])
        finally:
            export.unlink(missing_ok=True)
        if failures:
            raise RuntimeError('MQTT fixture cleanup failed: ' + ', '.join(failures))


def main():
    artifact = json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))
    if not (artifact.get('mqtt_enabled') and artifact.get('ai_enabled') and mqtt.current()
            and backend.health() and local_ai.health() and local_ai.matches_running_source()):
        raise RuntimeError('Start the current local stack first')
    fingerprint, ai_hash = sources(), local_ai.source_fingerprint()
    run = uuid.uuid4().hex
    folder = PRIVATE / ('assistant-' + run)
    folder.mkdir()
    fixture = folder / 'fixture.txt'
    fixture.write_bytes(TEXT.encode('utf-8'))
    config = database.load()

    def sql(statement):
        return database.sql(config, statement, 'family_health', app=True)

    def active_grant():
        return sql(f"SELECT count(*) FROM profile_access_grants WHERE profile_id='{profile}' AND viewer_user_id='{vid}' AND status='ACTIVE';") != '0'

    def publications():
        return sql(f"SELECT document_id FROM knowledge_documents WHERE uploaded_by='{uid}' AND content_sha256='{digest(fixture)}' AND effective;").splitlines()

    owner = reader = profile = None
    granted = admin = False
    try:
        owner = user()
        reader = user()
        uid, vid = (str(uuid.UUID(a['id'])) for a in (owner, reader))
        token = owner['token']
        profile = str(uuid.UUID(request('POST', '/api/profiles', token, {'fullName':'Hồ sơ AI mô phỏng'}, expected=201)['profile_id']))
        path = '/api/profiles/' + profile
        dev, begin, end = measurements(folder, token, path)
        print('PASS seven synthetic MQTT samples, four valid, known averages and session closed', flush=True)
        request('PUT', path + '/grants', token, {'viewerEmail':reader['email'], 'canViewHealth':True,
                'canReceiveAlert':False, 'canManageAlert':False, 'canManageProfile':False, 'canManageDevice':False})
        granted = True
        admin = True
        operator(owner['email'], 'grant')
        question = (f'Tính nhịp tim và SpO₂ trung bình của hồ sơ đã chọn từ {begin} đến trước {end}. '
                    'Đồng thời giải thích theo tài liệu: khi cảm biến không tiếp xúc, ứng dụng phải hiển thị số đo trực tiếp như thế nào?')
        env = dict(os.environ, FH_AI_RUN=run, FH_AI_OWNER=token, FH_AI_READER=reader['token'],
                   FH_AI_PROFILE=profile, FH_AI_READER_ID=vid, FH_AI_QUESTION=question)
        log = folder / 'flutter.log'
        print('Running Flutter document and chat flows, private log under ' + folder.name, flush=True)
        with log.open('xb') as stream:
            result = subprocess.run(['powershell.exe','-NoProfile','-File',str(ROOT/'scripts/flutter.ps1'),
                                     'test','--no-pub','--reporter','expanded','live/assistant_test.dart'],
                                    cwd=ROOT/'client', env=env, stdin=subprocess.DEVNULL, stdout=stream,
                                    stderr=subprocess.STDOUT, timeout=770, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode or b'+1: All tests passed!' not in log.read_bytes():
            raise RuntimeError('Inspect private ' + folder.name + '/flutter.log')
        if publications() or active_grant():
            raise RuntimeError('Flutter scenario did not withdraw the source or revoke access')
        vectors = int(sql(f"""SELECT count(*) FROM knowledge_documents d JOIN document_chunks c USING(document_id)
           WHERE d.uploaded_by='{uid}' AND d.approved_by='{uid}' AND NOT d.effective AND d.index_state='INDEXED'
           AND d.content_sha256='{digest(fixture)}' AND vector_dims(c.embedding)=768;"""))
        if not vectors or sql(f"SELECT count(*) FROM ai_conversations WHERE user_id='{vid}';") != '0':
            raise RuntimeError('Vector indexing or conversation deletion was not persisted')
        print('PASS Flutter upload, review, index, publish, hybrid answer, RAG, chat history and redaction', flush=True)
    finally:
        errors = []
        if admin:
            try:
                for doc_id in publications():
                    request('PUT', f'/api/knowledge/documents/{uuid.UUID(doc_id)}/publication', token, {'effective':False})
            except Exception:
                errors.append('source withdrawal')
            try:
                if request('GET','/api/auth/me',token)['knowledge_admin']:
                    operator(owner['email'], 'revoke')
            except Exception:
                errors.append('admin revoke')
        if granted:
            try:
                if active_grant():
                    request('DELETE', path + '/grants/' + vid, token, expected=204)
            except Exception:
                errors.append('grant revoke')
        for account in (owner, reader):
            if account:
                try:
                    request('POST', '/api/auth/logout', account['token'], expected=204)
                except Exception:
                    errors.append('logout')
        if errors:
            raise RuntimeError('Assistant fixture cleanup failed: ' + ', '.join(errors))
    audit = sql(f"""SELECT count(*),bool_and(NOT knowledge_admin),
        (SELECT count(*) FROM auth_sessions WHERE user_id IN ('{uid}','{vid}') AND revoked_at IS NULL AND expires_at>now()),
        (SELECT count(*) FROM device_assignments WHERE device_id='{dev}' AND ended_at IS NULL)
        FROM user_accounts WHERE user_id IN ('{uid}','{vid}') AND email LIKE 'local-ai-%@example.test';""")
    if audit != '2|t|0|0' or dev in mqtt.settings()['accounts'] or active_grant() or publications():
        raise RuntimeError('Synthetic privileges, sessions or device still active')
    if (sources()!=fingerprint or artifact!=json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))
            or ai_hash!=local_ai.source_fingerprint() or not local_ai.matches_running_source()):
        raise RuntimeError('Runtime or sources changed during verification')
    out = ROOT / 'output/local-assistant'
    out.mkdir(exist_ok=True)
    captures = {}
    for image in IMAGES:
        png = folder / (image+'.png')
        if not png.read_bytes().startswith(b'\x89PNG\r\n\x1a\n'):
            raise RuntimeError('Missing Flutter capture')
        target = out / png.name
        target.write_bytes(png.read_bytes())
        captures[target.relative_to(ROOT).as_posix()] = digest(target)
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), source_files=fingerprint,
                  backend_jar_sha256=artifact['sha256'], ai_source_fingerprint=ai_hash, captures=captures,
                  chat_model=CONFIG['chat_model'], embedding_model=CONFIG['embedding_model_id'],
                  indexed_768d_chunks=vectors, uploaded_reviewed_indexed_published_via_flutter=True,
                  unpublished_denied_to_viewer=True, actual_model_questions=2, actual_hybrid_with_citation=True,
                  synthetic_measurements=7, valid_samples=4, mean_heart_rate=85, mean_spo2=97.5,
                  flutter_archive_reopen_delete_verified=True, chat_redacted_on_grant_revoke=True,
                  cited_source_opened_and_withdrawn=True, synthetic_cleanup_verified=True,
                  native_picker=False, native_build=False, physical_device=False,
                  corpus='synthetic technical TXT only', medical_quality_verified=False, complete_system=False)
    (ROOT/'output/local-assistant-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print('PASS synthetic grants, admin, sessions, device and publication cleanup verified')


if __name__ == '__main__':
    main()
