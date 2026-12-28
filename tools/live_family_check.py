"""Check A01-A08 through Flutter Test and local HTTPS with two synthetic accounts."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import uuid

import local_backend as backend
import local_database as database

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / '.runtime/local-stack'


def sources():
    files = [Path(__file__).resolve(), ROOT / 'client/live/family_test.dart',
             ROOT / 'client/pubspec.lock', *sorted((ROOT / 'client/lib').rglob('*.dart'))]
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def main():
    artifact = json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))
    if not backend.health():
        raise RuntimeError('Start the project Backend first')
    source = sources()
    run = uuid.uuid4().hex
    config = database.load()
    owner, viewer = f'owner-{run}@example.test', f'viewer-{run}@example.test'

    def sql(query):
        return database.sql(config, query, 'family_health', app=True)

    log = PRIVATE / ('family-widget-' + run + '.log')
    with log.open('xb') as stream:
        result = subprocess.run(
            ['powershell.exe', '-NoProfile', '-File', str(ROOT / 'scripts/flutter.ps1'),
             'test', '--no-pub', '--reporter', 'expanded', 'live/family_test.dart'],
            cwd=ROOT / 'client', env=dict(os.environ, FH_FAMILY_FIXTURE=run),
            stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, timeout=480,
            creationflags=subprocess.CREATE_NO_WINDOW)
    remaining = sql(f"""SELECT count(*) FROM auth_sessions s JOIN user_accounts u ON s.user_id=u.user_id
                         WHERE u.email IN ('{owner}','{viewer}') AND s.revoked_at IS NULL AND s.expires_at>now();""")
    if remaining != '0':
        raise RuntimeError('Unclosed test session, inspect ' + log.name)
    if result.returncode or b'+1: All tests passed!' not in log.read_bytes():
        raise RuntimeError('Live family workflow failed. Inspect private ' + log.name)
    proof = sql(f"""SELECT count(*) FROM user_accounts a
        JOIN families f ON f.created_by=a.user_id
        JOIN family_memberships own ON own.family_id=f.family_id AND own.user_id=a.user_id
        JOIN family_invitations i ON i.family_id=f.family_id AND i.invited_by=a.user_id
        JOIN user_accounts b ON b.email=i.invited_email
        JOIN family_memberships m ON m.family_id=f.family_id AND m.user_id=b.user_id
        JOIN family_profile_links l ON l.family_id=f.family_id
        JOIN health_profiles p ON p.profile_id=l.profile_id
        JOIN profile_manager_grants mgr ON mgr.profile_id=p.profile_id AND mgr.manager_user_id=a.user_id
        JOIN profile_access_grants g ON g.profile_id=p.profile_id AND g.viewer_user_id=b.user_id
        WHERE a.email='{owner}' AND b.email='{viewer}'
          AND NOT a.knowledge_admin AND NOT b.knowledge_admin AND i.accepted_at IS NOT NULL
          AND own.role='OWNER' AND own.status='ACTIVE' AND m.role='MANAGER' AND m.status='LEFT'
          AND mgr.status='ACTIVE' AND g.status='REVOKED'
          AND g.can_view_health AND g.can_receive_alert AND NOT g.can_manage_device
          AND NOT g.can_manage_profile AND NOT g.can_manage_alert
          AND (SELECT count(*) FROM audit_logs WHERE actor_user_id=a.user_id AND target_id=p.profile_id
               AND action='PROFILE_ACCESS_GRANTED')=2
          AND EXISTS(SELECT 1 FROM audit_logs WHERE actor_user_id=a.user_id AND target_id=p.profile_id
                     AND action='PROFILE_ACCESS_REVOKED');""")
    if proof != '1':
        raise RuntimeError('Invitation, roles, membership, grants or audit did not match the fixture')
    if sources() != source or json.loads(backend.ARTIFACT.read_text(encoding='utf-8')) != artifact:
        raise RuntimeError('Application changed during the live check')
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), backend_jar_sha256=artifact['sha256'],
                  source_files=source, actual_flutter_widget_https_postgresql=True,
                  synthetic_accounts=2, real_email_sent=False, native_build=False,
                  flows=['registration, repeated login and logout', 'edit display name',
                         'create and rename family', 'invite, accept and leave',
                         'change member to manager without granting health data',
                         'create and rename profile', 'link profile to family',
                         'grant, edit while preserving prior rights, revoke and check visibility'],
                  grant_audit_verified=True,viewer_left=True,viewer_grant_revoked=True,
                  active_synthetic_sessions=0, complete_system=False)
    (ROOT / 'output/local-family-verification.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print('PASS Flutter A01-A08 via HTTPS, role separation, grant edits, revocation and PostgreSQL audit')


if __name__ == '__main__':
    main()
