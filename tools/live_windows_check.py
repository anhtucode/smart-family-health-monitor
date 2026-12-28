"""Run a separate Flutter Windows release test with a synthetic loopback user."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import uuid

import windows_release as win
import local_backend as backend
import local_database as database

TEST = win.WIN / "native_check.dart"


def main():
    release = json.loads(win.REPORT.read_text(encoding="utf-8"))
    if not re.fullmatch(r"Windows-x64(?:-[a-z0-9_]+)?", release["folder"]):
        raise ValueError("Unexpected release directory")
    folder = win.OUT / release["folder"]
    if (not backend.health() or not release["first_frame_verified"] or
        win.sources() != release["source_files"] or win.inventory(folder) != release["artifacts"] or
        win.digest(win.CA) != release["ca_sha256"]):
        raise RuntimeError("Start local services and rebuild the current client first")
    run = uuid.uuid4().hex
    work = win.ROOT / ".runtime/local-stack" / ("windows-"+run)
    work.mkdir()
    test = work / "app"
    test_hash = win.digest(TEST)
    artifact = json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))
    print("Building independent Windows test snapshot", flush=True)
    win.assemble("windows/native_check.dart",work / "test")
    shutil.copytree(folder,test)
    shutil.copy2(work / "test/windows/app.so",test / "data/app.so")
    if win.inventory(work / "test/flutter_assets") != win.inventory(folder / "data/flutter_assets"):
        raise RuntimeError("Asset set differs from release")
    print("Running compiled Flutter Windows test with local HTTPS and WSS",flush=True)
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    with (work / "native.log").open("xb") as log:
        result = subprocess.run([test / win.EXE],cwd=test,env=dict(os.environ,FH_WINDOWS_FIXTURE=run),
                                stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                                startupinfo=info,timeout=175)
    trace = (test / "check.txt").read_text().splitlines() if (test / "check.txt").is_file() else []
    config = database.load()
    row = database.sql(config,f"""SELECT count(*), count(*) FILTER (WHERE s.revoked_at IS NOT NULL),
        count(*) FILTER (WHERE s.revoked_at IS NULL AND s.expires_at>now())
        FROM auth_sessions s JOIN user_accounts u ON u.user_id=s.user_id
        WHERE u.email='win-{run}@example.test' AND NOT u.knowledge_admin
        AND EXISTS(SELECT 1 FROM profile_manager_grants g JOIN health_profiles p ON p.profile_id=g.profile_id
                   WHERE g.manager_user_id=u.user_id AND g.status='ACTIVE');""","family_health",app=True)
    if result.returncode or row != "2|2|0" or trace != ["login","register","create","profile","wss","relogin","pass"]:
        raise RuntimeError(f"Windows test {run} failed: {trace}, exit {result.returncode}, session counts {row}")
    if (test_hash != win.digest(TEST) or win.sources() != release["source_files"] or
        win.inventory(folder) != release["artifacts"] or json.loads(backend.ARTIFACT.read_text(encoding="utf-8")) != artifact):
        raise RuntimeError("Application changed during verification")
    screenshots = win.OUT / "local-windows"
    screenshots.mkdir(exist_ok=True)
    captures = {}
    for name in ("login.png","profile.png"):
        src = test / name
        if not src.read_bytes().startswith(b"\x89PNG\r\n\x1a\n") or src.stat().st_size < 10000:
            raise RuntimeError("Missing rendered Flutter screen")
        shutil.copy2(src,screenshots / name)
        captures[name] = win.digest(src)
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(),release_sha256=win.digest(win.REPORT),
                  test_entry_sha256=test_hash,runner_sha256=win.digest(Path(__file__)),
                  native_test_aot_sha256=win.digest(test / "data/app.so"),
                  backend_jar_sha256=artifact["sha256"],captures=captures,steps=trace,
                  production_exe_same=True,separate_test_dart_entry=True,ui_callbacks=True,
                  real_os_mouse_and_keyboard=False,native_file_picker_verified=False,windows_push_verified=False,
                  synthetic_profile=True,https_verified=True,wss_initial_state_verified=True,
                  sessions_revoked=2,active_test_sessions=0,physical_measurements=False,complete_system=False)
    (win.OUT / "local-windows-verification.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print("PASS Native Windows Flutter forms, profile, WSS, repeat login, two sessions revoked in PostgreSQL")


if __name__ == "__main__":
    main()
