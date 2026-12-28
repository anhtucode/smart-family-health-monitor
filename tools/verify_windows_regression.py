"""Collect current Windows workflow evidence without claiming hardware or cloud tests."""
from datetime import datetime, timezone
import json

import local_backend as backend
import windows_release as win
from windows_evidence import verified_windows, workflow_evidence

REPORTS = {
    "monitoring": "windows-monitoring-verification.json",
    "history": "windows-history-verification.json",
    "rules": "windows-rules-verification.json",
    "assistant": "windows-assistant-verification.json",
    "picker": "windows-picker-verification.json",
}


def main():
    artifact = json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))
    jar = artifact["sha256"]
    if verified_windows(jar) != (True, True):
        raise RuntimeError("Current Windows package and native forms are not verified")
    checks = workflow_evidence(jar)
    if not all(checks.values()) or len(checks) != len(REPORTS):
        raise RuntimeError("Missing current Windows workflow evidence " +
                           ", ".join(k for k,v in checks.items() if not v))
    # Include the native helper and compare all files with the tested bundle.
    helper = win.notification_bundle()
    release = json.loads(win.REPORT.read_text(encoding="utf-8"))
    if win.inventory(helper) != win.inventory(win.OUT/release["folder"]/"notifications"):
        raise RuntimeError("Packaged notification helper differs from tested files")
    inputs = {name: json.loads((win.OUT/file).read_text(encoding="utf-8"))
              for name,file in REPORTS.items()}
    monitoring = inputs["monitoring"]
    result = dict(generated_at=datetime.now(timezone.utc).isoformat(),
        release_folder=release["folder"], release_report_sha256=win.digest(win.REPORT),
        backend_jar_sha256=jar, current_native_forms_https_wss_verified=True,
        workflow_checks=checks,
        evidence={name:dict(file=file,sha256=win.digest(win.OUT/file)) for name,file in REPORTS.items()},
        monitoring=dict(valid_measurements=monitoring["valid_measurements"],
            stored_red_ir_pairs=monitoring["stored_red_ir_pairs"], stored_chunks=monitoring["stored_chunks"],
            completed_session=monitoring["session_completed"],
            device_unassigned=monitoring["device_unassigned"]),
        history=dict(observed=inputs["history"]["observed"],valid=inputs["history"]["valid"],
            in_app_read_acknowledged=inputs["history"]["in_app_read_acknowledged"]),
        rules=dict(stale_update_http_status=inputs["rules"]["stale_update_http_status"],
            final_rule_enabled=inputs["rules"]["final_rule_enabled"]),
        assistant=dict(citation_page=inputs["assistant"]["citation_page"],
            source_and_profile_revoke_verified=inputs["assistant"]["withdrawal_and_profile_revoke_verified"]),
        picker=dict(actions=inputs["picker"]["native_dialog_actions"],
            claim_replay_http_status=inputs["picker"]["replay_http_status"]),
        synthetic_data=True, independent_dart_test_entries=True,
        physical_keyboard_and_mouse_verified=False, physical_sensor_verified=False,
        real_push_delivery_verified=False, android_apk_verified=False,
        internet_vps_deployment_verified=False, complete_system=False)
    (win.OUT/"windows-workflows-verification.json").write_text(
        json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print("PASS current Windows package, native forms and all five workflow checks")


if __name__ == "__main__":
    main()
