"""Reject stale Windows native evidence after a client, CA, JAR or test change."""
import json
import hashlib
from pathlib import Path
import re


def verified_windows(jar_hash):
    report = Path(__file__).resolve().parents[1] / "output/windows-release.json"
    if not report.is_file():
        return False, False
    import windows_release as win
    release = json.loads(report.read_text(encoding="utf-8"))
    folder = release["folder"]
    if not re.fullmatch(r"Windows-x64(?:-[a-z0-9_]+)?", folder):
        return False, False
    files = release["artifacts"]
    required = {win.EXE,"flutter_windows.dll","data/app.so","data/icudtl.dat","data/flutter_assets/assets/local-ca.pem"}
    if not (release.get("first_frame_verified") and release.get("flutter_aot_release")
            and required <= files.keys() and win.inventory(win.OUT / folder) == files
            and win.sources() == release["source_files"] and release["origin"] == win.ORIGIN
            and win.digest(win.CA) == release["ca_sha256"] == files["data/flutter_assets/assets/local-ca.pem"]):
        return False, False
    live = win.OUT / "local-windows-verification.json"
    if not live.is_file():
        return True, False
    proof = json.loads(live.read_text(encoding="utf-8"))
    current = (proof["release_sha256"] == win.digest(report) and proof["backend_jar_sha256"] == jar_hash
               and proof["test_entry_sha256"] == win.digest(win.WIN / "native_check.dart")
               and proof["runner_sha256"] == win.digest(win.ROOT / "tools/live_windows_check.py")
               and proof["native_test_aot_sha256"] != files["data/app.so"]
               and proof["steps"] == ["login","register","create","profile","wss","relogin","pass"]
               and proof["https_verified"] and proof["wss_initial_state_verified"]
               and proof["active_test_sessions"] == 0 and proof["sessions_revoked"] == 2
               and proof["captures"] == {name:win.digest(win.OUT / "local-windows" / name)
                                         for name in ("login.png","profile.png")})
    return True, current


def workflow_evidence(jar_hash):
    """Bind optional native checks to the actual client, backend, models and capture files."""
    import windows_release as win
    root = Path(__file__).resolve().parents[1]
    out = root / "output"
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def matches(record, files, captures):
        expected = {p:digest(root / p) for p in files if (root / p).is_file()}
        screens = {name:digest(out / "local-windows" / name)
                   for name in captures if (out / "local-windows" / name).is_file()}
        return (len(expected)==len(files) and len(screens)==len(captures)
                and record.get("source_files")==expected and record.get("captures")==screens
                and record.get("backend_jar_sha256")==jar_hash)

    result = {"windows_native_monitoring_verified":False,"windows_native_assistant_verified":False,
              "windows_native_picker_verified":False,"windows_native_history_verified":False,
              "windows_native_rules_verified":False}
    if not jar_hash or not all(verified_windows(jar_hash)):
        return result
    shared = {"output/windows-release.json","client/windows/monitor_check.dart","client/windows/native_check.dart"}
    picker = out / "windows-picker-verification.json"
    if picker.is_file():
        check = json.loads(picker.read_text(encoding="utf-8"))
        inputs = shared | {"client/windows/picker_check.dart","client/tool/enrollment_qr.dart",
                 "tools/windows_picker_build.py","tools/windows_picker_driver.py","tools/live_windows_picker.py",
                 "tools/live_ai_check.py","tools/live_iot_check.py","output/pdf/kiem-thu-hien-thi.pdf"}
        result["windows_native_picker_verified"] = (
            matches(check,inputs,{"qr-confirm.png"})
            and check.get("steps")==["cancel-image","cancel-document","select-text","text-verified",
                "select-qr","confirm-qr","claimed","select-pdf","pdf-selected","uploaded"]
            and check.get("native_dialog_actions")==["cancel-image","cancel-document","select-text",
                "select-qr","select-pdf"]
            and check.get("replay_http_status")==409 and check.get("pdf_published") is False
            and check.get("pdf_indexed") is False
            and all(check.get(key) is True for key in ("same_windows_runner_and_assets","separate_test_entry",
                "private_windows_desktop","qr_and_document_cancel_verified","unicode_txt_read_exactly",
                "qr_confirmation_required","device_claimed_in_postgresql","pdf_bytes_and_metadata_match",
                "synthetic_cleanup_verified")))
    monitor = out / "windows-monitoring-verification.json"
    if monitor.is_file():
        check = json.loads(monitor.read_text(encoding="utf-8"))
        result["windows_native_monitoring_verified"] = (
            matches(check,shared | {"tools/live_windows_monitor.py","tools/windows_simulator.py"},
                    {"live.png","history.png","ppg-page-2.png"})
            and check.get("stored_chunks",0)>=28 and check.get("ppg_chart_chunk")==25
            and check.get("ppg_page_forward_and_back") is True
            and check.get("commands")=="START-ACKNOWLEDGED,STOP-ACKNOWLEDGED"
            and check.get("valid_measurements",0)>=5 and check.get("stored_red_ir_pairs",0)>0
            and all(check.get(key) is True for key in ("windows_native_test","qr_decoded_then_claimed_by_code",
                    "session_completed","manifest_present","history_opened","device_unassigned",
                    "fixture_logout_and_broker_cleanup")))
    assistant = out / "windows-assistant-verification.json"
    if assistant.is_file():
        check = json.loads(assistant.read_text(encoding="utf-8"))
        inputs = shared | {"client/windows/assistant_check.dart","output/pdf/kiem-thu-hien-thi.pdf",
            "tools/live_windows_assistant.py","tools/live_ai_check.py","tools/live_assistant_check.py",
            "tools/live_pdf_rag_check.py","tools/live_iot_check.py","tools/windows_pdf_fixture.py"}
        files = sorted((root / "ai/assistant").rglob("*.py"))+[root / "ai/requirements.txt"]
        fingerprint = hashlib.sha256("\n".join(p.relative_to(root).as_posix()+":"+digest(p) for p in files).encode()).hexdigest()
        result["windows_native_assistant_verified"] = (
            matches(check,inputs,{"windows-chat.png","windows-source.png"})
            and check.get("ai_source_fingerprint")==fingerprint and check.get("citation_page")==2
            and check.get("steps")==["chat","selected","answered","hybrid","reopen","source","paging",
                                     "withdrawn","revoked","deleted"]
            and all(check.get(key) is True for key in ("windows_exe_same","separate_test_entry",
                    "native_hybrid_displayed","citation_exact_chunk","vietnamese_pdf_text_verified",
                    "withdrawal_and_profile_revoke_verified","conversation_deleted","synthetic_cleanup_verified")))
    rules = out / "windows-rules-verification.json"
    if rules.is_file():
        check = json.loads(rules.read_text(encoding="utf-8"))
        inputs = shared | {"client/windows/rules_check.dart","tools/live_windows_rules.py"}
        result["windows_native_rules_verified"] = (
            matches(check,inputs,{"rule-created.png","rule-disabled.png"})
            and check.get("steps")==["management","created","edited-disabled","complete"]
            and check.get("stale_update_http_status")==409 and check.get("final_rule_enabled") is False
            and check.get("native_aot_sha256") != json.loads(win.REPORT.read_text())["artifacts"]["data/app.so"]
            and all(check.get(key) is True for key in ("same_runner_and_assets","separate_dart_test_entry",
                "native_rule_created_edited_disabled","postgresql_verified","stale_update_did_not_change_rule",
                "synthetic_session_revoked","synthetic_thresholds_only")))
    history = out / "windows-history-verification.json"
    if history.is_file():
        check = json.loads(history.read_text(encoding="utf-8"))
        native = check.get("native_windows", {})
        paths = shared | {"client/windows/history_check.dart","tools/windows_history_driver.py"}
        captures = {"history-summary.png","alert-detail.png","notification-acknowledged.png"}
        native_inputs = dict(native, backend_jar_sha256=check.get("backend_jar_sha256"))
        main_files = check.get("source_files", {})
        result["windows_native_history_verified"] = (
            matches(native_inputs,paths,captures)
            and bool(main_files) and all((root / p).is_file() and digest(root / p)==sha
                                        for p,sha in main_files.items())
            and native.get("steps")==["summary","older","newer","seven-days","alert-detail",
                                     "read","acknowledged","unread-filter","complete"]
            and native.get("same_release_runner_and_assets") is True
            and native.get("separate_dart_test_entry") is True
            and native.get("test_aot_sha256") != json.loads(win.REPORT.read_text())["artifacts"]["data/app.so"]
            and check.get("native_windows_https_postgresql_mqtt") is True
            and check.get("observed")==52 and check.get("valid")==50
            and check.get("in_app_read_acknowledged") is True
            and check.get("synthetic_session_device_and_broker_cleanup_verified") is True)
    return result
