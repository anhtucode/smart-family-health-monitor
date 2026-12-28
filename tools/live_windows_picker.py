"""Actual Windows dialogs, enrollment, and a private PDF upload on the local HTTPS stack."""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import uuid

import local_backend as backend
import local_database as db
import windows_release as win
from live_ai_check import request, user, operator
from live_iot_check import provision
from windows_picker_build import build_inputs
from windows_picker_driver import prepare, drive, DIALOG_STEPS

PDF = win.OUT / "pdf/kiem-thu-hien-thi.pdf"
TEST_PDF = "9c7b99f191b692ee1d77ae4de67a86b36aedc127c3f8cf3bfa142097f6a9e5b1"
PHASES = ["cancel-image", "cancel-document", "select-text", "text-verified", "select-qr",
          "confirm-qr", "claimed", "select-pdf", "pdf-selected", "uploaded"]


def sources():
    files = (Path(__file__), win.ROOT / "client/tool/enrollment_qr.dart", PDF,
             *(win.ROOT / "tools" / p for p in ("windows_picker_driver.py","live_ai_check.py","live_iot_check.py")))
    return {**build_inputs(), **{f.relative_to(win.ROOT).as_posix(): win.digest(f) for f in files}}


def ensure(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def main():
    artifact = json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))
    ensure(backend.health() and backend.record() == artifact["process"]
           and win.digest(win.ROOT / artifact["path"]) == artifact["sha256"], "Verify the running backend first")
    ensure(win.digest(PDF) == TEST_PDF, "Synthetic PDF was changed")
    original = sources()
    app = prepare()
    release = json.loads(win.REPORT.read_text(encoding="utf-8"))
    for rel, sha in release["artifacts"].items():
        if rel != "data/app.so":
            ensure(win.digest(app / rel) == sha, "Test binary or assets differ from release")
    export = app.parent / "device.json"
    qr = app / DIALOG_STEPS["select-qr"]
    shutil.copyfile(PDF, app / DIALOG_STEPS["select-pdf"])
    cfg = db.load()
    title = "Kiểm thử chọn tệp " + uuid.uuid4().hex[:12]

    def sql(stmt):
        return db.sql(cfg, stmt, "family_health", app=True)

    account = None
    grant_attempted = False
    try:
        device = provision(export)
        dev = str(uuid.UUID(device["device_id"]))
        subprocess.run(["powershell.exe", "-NoProfile", "-File", str(win.ROOT / "scripts/dart.ps1"),
                        "tool/enrollment_qr.dart", str(export)], cwd=win.CLIENT, timeout=90, check=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        Path(str(export) + ".claim.png").rename(qr)
        account = user()
        uid = str(uuid.UUID(account["id"]))
        token = account["token"]
        request("POST","/api/profiles",token,{"fullName":"Hồ sơ thử"},expected=201)
        grant_attempted = True
        operator(account["email"], "grant")
        print("Prepared one synthetic profile, device QR, TXT and PDF", flush=True)
        progress, actions = drive(app, {"FH_PICKER_RUN":"full","FH_PICKER_TOKEN":token,"FH_PICKER_TITLE":title})
        ensure(progress == PHASES and actions == list(DIALOG_STEPS), "Incomplete native file selection flow")
        expected = sql(f"""SELECT count(*) FROM devices d JOIN device_enrollment_tokens t USING(device_id)
            WHERE d.device_id='{dev}' AND d.claimed_by='{uid}' AND t.claimed_at IS NOT NULL
              AND NOT EXISTS (SELECT FROM device_assignments WHERE device_id=d.device_id);""")
        ensure(expected == "1", "Claim was not bound to this exact device or it was auto-assigned")
        request("POST","/api/devices/claim",token,{"token":device["enrollment_token"]},expected=409)
        document = str(uuid.UUID(sql(f"""SELECT document_id FROM knowledge_documents
            WHERE uploaded_by='{uid}' AND approval_state='PENDING' AND NOT effective
            AND index_state='NOT_INDEXED' AND content_sha256='{TEST_PDF}';""")))
        path = "/api/knowledge/documents/" + document
        detail = request("GET", path, token)
        ensure(detail["title"] == title and detail["publisher"] == "Smart Family Health"
               and detail["version"] == "QA-1", "Upload form metadata mismatch")
        ensure(request("GET", path+"/file", token) == PDF.read_bytes(), "Uploaded PDF differs from fixture")
        request("POST",path+"/review",token,{"decision":"REJECTED"})
        print("PASS one-time QR claim, repeat denied and original PDF bytes returned over HTTPS",flush=True)
    finally:
        for f in (qr, Path(str(export) + ".claim.png"), export):
            f.unlink(missing_ok=True)
        if account:
            try:
                if grant_attempted:
                    operator(account["email"], "revoke")
            finally:
                request("POST","/api/auth/logout",account["token"],expected=204)
    result = sql(f"""SELECT
         (SELECT count(*) FROM user_accounts WHERE user_id='{uid}' AND NOT knowledge_admin),
         (SELECT count(*) FROM auth_sessions WHERE user_id='{uid}' AND revoked_at IS NULL),
         (SELECT count(*) FROM knowledge_documents WHERE uploaded_by='{uid}' AND document_id='{document}'
                 AND approval_state='REJECTED' AND NOT effective AND index_state='NOT_INDEXED'),
         (SELECT count(*) FROM document_chunks WHERE document_id='{document}');""")
    ensure(result == "1|0|1|0", "Synthetic permission, login, or document cleanup failed")
    ensure(sources() == original and json.loads(backend.ARTIFACT.read_text(encoding="utf-8")) == artifact,
           "Release, runtime or test changed during verification")
    shot = app / "qr-confirm.png"
    ensure(shot.read_bytes().startswith(b"\x89PNG\r\n\x1a\n") and shot.stat().st_size > 10000,
           "Missing confirmation screen")
    target = win.OUT / "local-windows" / shot.name
    shutil.copyfile(shot, target)
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), source_files=original,
                  backend_jar_sha256=artifact["sha256"], test_entry_sha256=win.digest(app / "data/app.so"),
                  captures={shot.name:win.digest(target)}, steps=progress, native_dialog_actions=actions,
                  same_windows_runner_and_assets=True, separate_test_entry=True, private_windows_desktop=True,
                  qr_and_document_cancel_verified=True, unicode_txt_read_exactly=True,
                  qr_confirmation_required=True, device_claimed_in_postgresql=True, replay_http_status=409,
                  pdf_bytes_and_metadata_match=True, pdf_published=False, pdf_indexed=False,
                  synthetic_cleanup_verified=True, human_mouse_or_keyboard_tested=False,
                  actual_camera_verified=False, android_picker_verified=False, complete_system=False)
    (win.OUT / "windows-picker-verification.json").write_text(json.dumps(report, indent=2)+"\n",encoding="utf-8")
    print("PASS isolated Windows picker, unassigned test device, unpublished rejected PDF and revoked admin session")


if __name__ == "__main__":
    main()
