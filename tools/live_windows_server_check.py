"""Exercise a separate server-client build against the real loopback HTTPS stack."""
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
import windows_server_release as server
from windows_evidence import verified_windows, workflow_evidence

ORIGIN = "https://localhost:8443"
REPORT = win.OUT/"windows-server-build-check.json"


def sources():
    return {**server.sources(), **{p.relative_to(win.ROOT).as_posix():win.digest(p) for p in
        [Path(__file__),win.WIN/"native_check.dart",win.WIN/"server_tls_check.dart"]}}


def native_run(app, work, env):
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    with (work/"native.log").open("xb") as log:
        result = subprocess.run([app/win.EXE],cwd=app,env=dict(os.environ,**env),
            stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,startupinfo=info,timeout=175)
    if result.returncode:
        raise RuntimeError("Native server-client check failed in private "+work.name)


def main():
    artifact = json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))
    jar = artifact["sha256"]
    if not backend.health() or verified_windows(jar) != (True,True):
        raise RuntimeError("Verify local services and the current Windows forms first")
    checked = sources()
    base_report = win.digest(win.REPORT)
    baseline_workflows = workflow_evidence(jar)
    built = server.build(ORIGIN,True,report=REPORT,verification_only=True)
    package = win.OUT/built["folder"]
    work = Path(tempfile.mkdtemp(dir=backend.PRIVATE,prefix="server-client-check-"))
    app = work/"trusted"
    print("Building native forms with the server-client configuration",flush=True)
    server.assemble("windows/native_check.dart",work/"trusted-aot",ORIGIN,True)
    shutil.copytree(package,app)
    shutil.copy2(work/"trusted-aot/windows/app.so",app/"data/app.so")
    if win.inventory(work/"trusted-aot/flutter_assets") != win.inventory(package/"data/flutter_assets"):
        raise RuntimeError("Server-client test asset differences")
    run = uuid.uuid4().hex
    native_run(app,work,{"FH_WINDOWS_FIXTURE":run})
    trace = (app/"check.txt").read_text().splitlines()
    cfg = db.load()
    counts = db.sql(cfg,f"""SELECT count(*),count(*) FILTER (WHERE s.revoked_at IS NOT NULL),
        count(*) FILTER (WHERE s.revoked_at IS NULL AND s.expires_at>now())
        FROM auth_sessions s JOIN user_accounts u ON u.user_id=s.user_id
        WHERE u.email='win-{run}@example.test';""","family_health",app=True)
    if trace != ["login","register","create","profile","wss","relogin","pass"] or counts != "2|2|0":
        raise RuntimeError("Server-client forms or session cleanup failed")
    print("PASS server-configured Windows forms, HTTPS, WSS and two revoked sessions",flush=True)
    print("Building native check with system CA trust only",flush=True)
    negative = work/"untrusted"
    server.assemble("windows/server_tls_check.dart",work/"untrusted-aot",ORIGIN,False)
    shutil.copytree(package,negative)
    shutil.copy2(work/"untrusted-aot/windows/app.so",negative/"data/app.so")
    native_run(negative,negative,{})
    if (negative/"tls-check.txt").read_text() != "project-ca-not-trusted":
        raise RuntimeError("System trust unexpectedly accepted the private project CA")
    if (checked != sources() or base_report != win.digest(win.REPORT)
            or verified_windows(jar) != (True,True) or workflow_evidence(jar) != baseline_workflows
            or artifact != json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))
            or win.inventory(package) != built["artifacts"]):
        raise RuntimeError("Base package or server-client verification inputs changed")
    result = dict(generated_at=datetime.now(timezone.utc).isoformat(),source_files=checked,
        build_check_report_sha256=win.digest(REPORT),release_folder=built["folder"],
        origin=ORIGIN,loopback_only=True,native_forms_https_verified=True,native_wss_verified=True,
        sessions_revoked=2,active_test_sessions=0,system_trust_rejected_private_project_ca=True,
        separate_dart_test_entries=True,base_windows_package_and_evidence_unchanged=True,
        physical_keyboard_and_mouse=False,real_vps_contact_verified=False,
        public_vps_certificate_verified=False,complete_system=False)
    (win.OUT/"windows-server-client-verification.json").write_text(
        json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print("PASS default CA isolation and unchanged base Windows package",flush=True)


if __name__ == "__main__":
    main()
