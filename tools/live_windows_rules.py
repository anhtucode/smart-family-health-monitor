"""Verify native rule creation, editing and disabling with synthetic values."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid

import local_backend as backend
import local_database as db
import windows_release as win
from live_ai_check import request, user
from windows_evidence import verified_windows

STEPS = ['management', 'created', 'edited-disabled', 'complete']


def sources():
    paths = [Path(__file__), win.WIN / 'rules_check.dart', win.WIN / 'native_check.dart',
             win.WIN / 'monitor_check.dart', win.REPORT]
    return {p.relative_to(win.ROOT).as_posix(): win.digest(p) for p in paths}


def main():
    artifact = json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))
    if not backend.health() or verified_windows(artifact['sha256']) != (True, True):
        raise RuntimeError('Start local services and verify current Windows forms first')
    checked = sources()
    release = json.loads(win.REPORT.read_text(encoding='utf-8'))
    work = Path(tempfile.mkdtemp(dir=backend.PRIVATE, prefix='native-rules-'))
    print('Building independent Windows alert-rule entry point', flush=True)
    win.assemble('windows/rules_check.dart', work / 'build')
    app = work / 'app'
    shutil.copytree(win.OUT / release['folder'], app)
    shutil.copy2(work / 'build/windows/app.so', app / 'data/app.so')
    if win.inventory(work / 'build/flutter_assets') != win.inventory(app / 'data/flutter_assets'):
        raise RuntimeError('Rule-test assets differ from release')
    account = user()
    profile = None
    try:
        token = account['token']
        profile = str(uuid.UUID(request('POST', '/api/profiles', token,
            {'fullName': 'Hồ sơ thử quy tắc Windows'}, expected=201)['profile_id']))
        path = '/api/profiles/' + profile + '/alert-rules'
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = subprocess.SW_HIDE
        with (work / 'native.log').open('xb') as log:
            result = subprocess.run([app / win.EXE], cwd=app, startupinfo=info,
                env=dict(os.environ, FH_RULES_PROFILE=profile, FH_RULES_BEARER=token),
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=180)
        trace = (app / 'progress.txt').read_text().splitlines() if (app / 'progress.txt').exists() else []
        if result.returncode or trace != STEPS:
            raise RuntimeError(f'Native rules failed in private {work.name}, steps {trace}')
        rule, = request('GET', path, token)
        rid = str(uuid.UUID(json.loads((app / 'rule.json').read_text())['rule_id']))
        if (rule['rule_id'] != rid or rule['enabled'] or rule['version'] != 2 or
                rule['max_value'] != 70 or rule['duration_seconds'] != 5):
            raise RuntimeError('Native change was not persisted')
        request('PUT', path + '/' + rid, token,
                dict(metric='HEART_RATE', maxValue=999, durationSeconds=0, enabled=True, version=1), expected=409)
        saved, = request('GET', path, token)
        if saved != rule:
            raise RuntimeError('Rejected stale change modified the rule')
        cfg = db.load()
        row = db.sql(cfg, f"SELECT metric,max_value,duration_seconds,enabled,version FROM alert_rules "
                         f"WHERE rule_id='{rid}' AND profile_id='{profile}';", 'family_health', app=True)
        if row != 'HEART_RATE|70|5|f|2':
            raise RuntimeError('PostgreSQL rule mismatch')
        print('PASS Windows created, edited and disabled the rule; stale update rejected', flush=True)
    finally:
        try:
            if profile:
                for current in request('GET', '/api/profiles/' + profile + '/alert-rules', account['token']):
                    if current['enabled']:
                        request('PUT', '/api/profiles/' + profile + '/alert-rules/' + current['rule_id'], account['token'],
                            dict(metric=current['metric'], minValue=current['min_value'], maxValue=current['max_value'],
                                 durationSeconds=current['duration_seconds'], version=current['version'], enabled=False))
        finally:
            request('POST', '/api/auth/logout', account['token'], expected=204)
    uid = str(uuid.UUID(account['id']))
    if db.sql(cfg, f"SELECT count(*) FROM auth_sessions WHERE user_id='{uid}' AND revoked_at IS NULL "
                   "AND expires_at>now();", 'family_health', app=True) != '0':
        raise RuntimeError('Test session remains active')
    if checked != sources() or verified_windows(artifact['sha256']) != (True, True):
        raise RuntimeError('Windows sources changed during verification')
    if artifact != json.loads(backend.ARTIFACT.read_text(encoding='utf-8')):
        raise RuntimeError('Backend changed during verification')
    captures = {}
    for name in ['rule-created.png', 'rule-disabled.png']:
        p = app / name
        if not p.read_bytes().startswith(b'\x89PNG\r\n\x1a\n') or p.stat().st_size < 10000:
            raise RuntimeError('Missing rule screenshot')
        shutil.copy2(p, win.OUT / 'local-windows' / name)
        captures[name] = win.digest(p)
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), source_files=checked,
        backend_jar_sha256=artifact['sha256'], steps=trace, captures=captures,
        native_aot_sha256=win.digest(app / 'data/app.so'), same_runner_and_assets=True,
        native_rule_created_edited_disabled=True, postgresql_verified=True, stale_update_http_status=409,
        stale_update_did_not_change_rule=True, final_rule_enabled=False, synthetic_session_revoked=True,
        separate_dart_test_entry=True, callback_driven=True, physical_keyboard_and_mouse=False,
        synthetic_thresholds_only=True, physical_sensor_tested=False, external_push_tested=False,
        complete_system=False)
    (win.OUT / 'windows-rules-verification.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print('PASS disabled rule and revoked test session verified in PostgreSQL')


if __name__ == '__main__':
    main()
