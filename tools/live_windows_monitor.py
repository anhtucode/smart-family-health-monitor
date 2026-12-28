"""Exercise an isolated native Flutter Windows client and a real local simulator."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid

import local_backend as backend
import local_database as db
import local_mqtt as mqtt
import windows_release as win
import windows_simulator as simulator
from live_ai_check import request
from live_iot_check import user, until
from windows_evidence import verified_windows


def sources():
    paths = [Path(__file__),Path(simulator.__file__),win.WIN / "monitor_check.dart",win.WIN / "native_check.dart",win.REPORT]
    return {p.relative_to(win.ROOT).as_posix():win.digest(p) for p in paths}


def main():
    artifact = json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))
    if not backend.health() or verified_windows(artifact["sha256"]) != (True,True):
        raise RuntimeError("Verify the packaged client and live Windows forms first")
    checked = sources()
    cfg = db.load()
    release = json.loads(win.REPORT.read_text(encoding="utf-8"))
    work = simulator.PRIVATE / ("native-monitor-"+uuid.uuid4().hex)
    work.mkdir()
    test = work / "app"
    print("Building Windows simulator test entry point",flush=True)
    win.assemble("windows/monitor_check.dart",work / "test")
    shutil.copytree(win.OUT / release["folder"],test)
    shutil.copy2(work / "test/windows/app.so",test / "data/app.so")
    if win.inventory(work / "test/flutter_assets") != win.inventory(test / "data/flutter_assets"):
        raise RuntimeError("Different asset set")
    account = user()
    uid = str(uuid.UUID(account["id"]))
    bearer = account["token"]
    dev = None

    def sql(query):
        return db.sql(cfg,query,"family_health",app=True)

    def exercise(qr,device_id):
        nonlocal dev
        dev = device_id
        shutil.copy2(qr,test / "claim.png")
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = subprocess.SW_HIDE
        with (work / "app.log").open("xb") as log:
            result = subprocess.run([test / win.EXE],cwd=test,env=dict(os.environ,FH_LOCAL_MONITOR=bearer),
                                    stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                                    startupinfo=info,timeout=220)
        progress = test / "progress.txt"
        steps = progress.read_text().splitlines() if progress.exists() else []
        print(steps,flush=True)
        if result.returncode or steps != ["management","claim","assign","start","realtime","stop","history","ppg-pages","unassign"]:
            raise RuntimeError("Native monitoring failed. Inspect private "+work.name)

    try:
        profile = str(uuid.UUID(request("POST","/api/profiles",bearer,{"fullName":"Hồ sơ thử giám sát"},expected=201)["profile_id"]))
        path = "/api/profiles/"+profile+"/monitoring"
        def status():
            return request("GET",path,bearer)
        try:
            simulator.run(True,exercise)
            if status().get("assigned") is not False:
                raise RuntimeError("Flutter did not end the assignment")
        finally:
            if dev and status().get("assigned"):
                until(status,lambda m:not m.get("pending_command") and
                      (m.get("session") or {}).get("state") != "ACTIVE",seconds=65)
                request("DELETE","/api/devices/"+dev+"/assignment",bearer,expected=204)
    finally:
        request("POST","/api/auth/logout",bearer,expected=204)
    if dev in mqtt.settings()["accounts"] or sql(f"SELECT count(*) FROM auth_sessions WHERE user_id='{uid}' AND revoked_at IS NULL;") != "0":
        raise RuntimeError("Live credentials after test")
    condition = f"a.profile_id='{profile}' AND a.device_id='{dev}' AND a.ended_at IS NOT NULL"
    commands = sql(f"""SELECT string_agg(command_type||'-'||c.state,',' ORDER BY requested_at)
         FROM monitoring_commands c JOIN device_assignments a USING(assignment_id) WHERE {condition};""")
    sid = str(uuid.UUID(sql(f"""SELECT s.session_id FROM monitoring_sessions s JOIN device_assignments a USING(assignment_id)
        JOIN devices d USING(device_id) JOIN device_enrollment_tokens t USING(device_id)
        WHERE {condition} AND s.state='COMPLETED' AND d.claimed_by='{uid}' AND t.claimed_at IS NOT NULL;""")))
    samples = int(sql(f"SELECT count(*) FROM health_measurements WHERE session_id='{sid}' AND quality='VALID';"))
    pairs = int(sql(f"""SELECT sum(c.sample_count) FROM ppg_chunks c JOIN ppg_recordings r USING(recording_id)
          WHERE r.session_id='{sid}' AND r.last_chunk_sequence IS NOT NULL AND c.storage_state='STORED';"""))
    chunks = int(sql(f"""SELECT count(*) FROM ppg_chunks c JOIN ppg_recordings r USING(recording_id)
          WHERE r.session_id='{sid}' AND r.last_chunk_sequence IS NOT NULL AND c.storage_state='STORED';"""))
    if commands != "START-ACKNOWLEDGED,STOP-ACKNOWLEDGED" or samples < 5 or pairs < 1 or chunks < 28:
        raise RuntimeError("Missing confirmations or stored samples")
    if checked != sources() or artifact != json.loads(backend.ARTIFACT.read_text(encoding="utf-8")):
        raise RuntimeError("Verification inputs changed")
    captures = {}
    for name in ("live.png","history.png","ppg-page-2.png"):
        src = test / name
        if not src.read_bytes().startswith(b"\x89PNG\r\n\x1a\n") or src.stat().st_size < 10000:
            raise RuntimeError("Missing rendered screen")
        shutil.copy2(src,win.OUT / "local-windows" / name)
        captures[name] = win.digest(src)
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(),source_files=checked,
                  backend_jar_sha256=artifact["sha256"],test_entry_sha256=win.digest(test / "data/app.so"),
                  captures=captures,windows_native_test=True,separate_dart_entry=True,
                  existing_synthetic_login_injected=True,qr_decoded_then_claimed_by_code=True,
                  native_file_picker_verified=False,commands=commands,distinct_displayed_rates_minimum=5,
                  valid_measurements=samples,stored_red_ir_pairs=pairs,manifest_present=True,
                  stored_chunks=chunks,ppg_page_forward_and_back=True,ppg_chart_chunk=25,
                  session_completed=True,history_opened=True,device_unassigned=True,
                  fixture_logout_and_broker_cleanup=True,physical_sensor_verified=False,complete_system=False)
    (win.OUT / "windows-monitoring-verification.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(f"PASS Windows simulation, {samples} valid measurements, {pairs} stored RED/IR pairs and clean STOP")


if __name__ == "__main__":
    main()
