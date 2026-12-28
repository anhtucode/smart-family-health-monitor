"""Summarize the latest Flutter checks without treating widget tests as native builds."""
from __future__ import annotations
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def log(path: Path) -> str:
    data = path.read_bytes()
    return data.decode("utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig", errors="replace")


def main() -> None:
    client = ROOT / "client"
    sources = sorted([*client.glob("lib/**/*.dart"), *client.glob("test/**/*.dart"),
                      *client.glob("live/**/*.dart"), *client.glob("tool/**/*.dart"),
                      client / "pubspec.yaml", client / "pubspec.lock", client / "analysis_options.yaml"])
    newest = max(p.stat().st_mtime_ns for p in sources)
    analysis = ROOT / ".runtime/flutter-analyze.log"
    tests = ROOT / ".runtime/flutter-test.log"
    if min(analysis.stat().st_mtime_ns, tests.stat().st_mtime_ns) < newest:
        raise SystemExit("Flutter checks are older than source. Run analyze and test first.")
    if "No issues found!" not in log(analysis):
        raise SystemExit("Flutter analyze has unresolved diagnostics.")
    passed = re.search(r"\+(\d+): All tests passed!", log(tests))
    if not passed:
        raise SystemExit("Flutter test did not report success.")
    push_names=re.findall(r"(?:test|testWidgets)\(\s*'([^']+)'",(client/'test/push_test.dart').read_text(encoding='utf-8'))
    push_tests=ROOT/'.runtime/flutter-push-test.log'
    # A serial expanded run records every test name. Concurrent reporters
    # may coalesce names, in which case require the separate focused run.
    full_log=log(tests)
    push_log=full_log
    if any('push_test.dart: '+name not in full_log for name in push_names):
        if not push_tests.is_file() or push_tests.stat().st_mtime_ns<newest or '+18: All tests passed!' not in log(push_tests):
            raise SystemExit('Current Push-specific test evidence is missing.')
        push_log=log(push_tests)
    if len(push_names)!=18 or any(name not in push_log for name in push_names):
        raise SystemExit('Push permission/session/registration/interaction tests are missing from the successful run.')
    history_names=re.findall(r"(?:test|testWidgets)\(\s*'([^']+)'",(client/'test/history_test.dart').read_text(encoding='utf-8'))
    if len(history_names)<5 or any('history_test.dart: '+name not in full_log for name in history_names):
        raise SystemExit('Missing history test results. Run the expanded suite with --concurrency=1.')
    raw_names=re.findall(r"testWidgets\(\s*'([^']+)'",(client/'test/raw_page_test.dart').read_text(encoding='utf-8'))
    if len(raw_names)<5 or any('raw_page_test.dart: '+name not in full_log for name in raw_names):
        raise SystemExit('Missing PPG paging, stale response or permission test results.')
    if any('event_list_test.dart: '+name not in full_log for name in (
        'Alert pages reset the cursor on filter and profile changes',
        'Acknowledgement keeps the current notification page and unread resets it')):
        raise SystemExit('Missing event list paging and acknowledgement tests.')
    grant_cases = (
        'Editing a grant changes only the requested rights and locks its email',
        'New grant form prevents accidental replacement of current rights',
        'Editing a grant cannot silently revoke all rights')
    if any('grants_test.dart: '+name not in full_log for name in grant_cases):
        raise SystemExit('Missing profile grant editing tests.')
    qr_cases = (
        'A generated PNG decodes to precisely the one-time enrollment token',
        'Foreign codes, URLs and invalid device QR payloads are rejected locally',
        'Switching accounts while selecting a QR never claims for the next user')
    if any('device_qr_test.dart: '+name not in full_log for name in qr_cases):
        raise SystemExit('Missing QR payload and account-switching tests.')
    if 'app_test.dart: Late socket closure allows reconnect and screen disposal' not in full_log:
        raise SystemExit('Missing monitor cancellation regression test.')
    if any('ai_ui_test.dart: ' + name not in full_log for name in (
            'A completed send cannot restore chat while the app is hidden',
            'Long profile lists scroll without pushing the question off screen')):
        raise SystemExit('Missing background chat and profile list regressions.')
    previews = sorted((ROOT / "output/client-preview").glob("*.png"))
    expected = {f'{name}-{size}.png' for name in ['login','monitoring','history','grants','assistant','knowledge','source'] for size in ['desktop','mobile']}
    if {p.name for p in previews} != expected or any(p.stat().st_mtime_ns < newest for p in previews):
        raise SystemExit("Render previews are missing or older than source.")
    sdk = json.loads((ROOT / ".tools/flutter-toolchain.json").read_text(encoding="utf-8"))
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "flutter": sdk["version"],
        "dart": sdk["dart_version"],
        "analysis": "No issues found",
        "passed_tests": int(passed.group(1)),
        "history_tests_passed": len(history_names),
        "ppg_paging_tests_passed": len(raw_names),
        "event_list_tests_passed": 2,
        "grant_editing_tests_passed": len(grant_cases),
        "device_qr_tests_passed": len(qr_cases),
        "push_coordinator_contract_tests_passed": len(push_names),
        "android_firebase_fid_adapter_source_prepared": True,
        "actual_firebase_device_delivery_verified": False,
        "native_windows_wns_integration_verified": False,
        "scope": "Dart HTTP loopback JSON/multipart/PNG contracts, session-switch race protection, profile permissions, QR enrollment, login/live/history/events/AI/chat/document/source widget flows, revocation/expiry/background/freshness, desktop/mobile synthetic rendering",
        "analysis_command": "scripts/flutter.ps1 analyze --no-pub" if "Analyzing client" in log(analysis) else "scripts/dart.ps1 analyze lib test live tool",
        "test_command": "scripts/flutter.ps1 test --no-pub --reporter expanded --concurrency=1",
        "source_fingerprint": hashlib.sha256("\n".join(f"{p.relative_to(ROOT).as_posix()} {digest(p)}" for p in sources).encode()).hexdigest(),
        "previews": {p.relative_to(ROOT).as_posix(): digest(p) for p in previews},
        "native_windows_build_verified": False,
        "native_android_build_verified": False,
        "ui_backend_end_to_end_verified": False,
        "native_file_picker_verified": False,
        "windows_plugin_links_verified": False,
        "actual_network_evidence": "output/local-client-verification.json (separate Dart HTTPS/WSS check, not native UI)",
        "pending": ["Android SDK license consent and installation; Gradle/source preparation only, see docs/android-build.md", "native UI/AI/backend end-to-end", "native file selection", "real Android Firebase registration/delivery and Windows WNS client integration", "hardware verification"],
        "complete_system": False,
    }
    from windows_evidence import verified_windows, workflow_evidence
    jar = ROOT / "backend/target/backend-0.1.0-SNAPSHOT.jar"
    built, native = verified_windows(digest(jar) if jar.is_file() else None)
    report["native_windows_build_verified"] = built
    report["windows_native_qa_forms_https_wss_verified"] = native
    report.update(workflow_evidence(digest(jar) if jar.is_file() else None))
    if report["windows_native_picker_verified"]:
        report["native_file_picker_verified"] = True
        report["pending"].remove("native file selection")
        report["pending"].append("Android system picker and manual mouse/keyboard checks")
    if report["windows_native_assistant_verified"]:
        report["pending"].remove("native UI/AI/backend end-to-end")
        report["pending"].append("Android chat on a device")
    if not built:
        report["pending"].append("Windows release build and first frame")
    if not native:
        report["pending"].append("Windows native registration, profile and WSS test")
    target = ROOT / "output/client-verification.json"
    assistant_file = ROOT / "output/local-assistant-verification.json"
    if assistant_file.is_file():
        assistant = json.loads(assistant_file.read_text(encoding="utf-8"))
        files = [*client.glob("lib/**/*.dart"), client / "pubspec.lock", client / "live/assistant_test.dart",
                 ROOT / "tools/live_assistant_check.py", ROOT / "tools/live_ai_check.py", ROOT / "tools/live_iot_check.py"]
        captures = [ROOT / "output/local-assistant" / (name + ".png")
                    for name in ("hybrid", "knowledge", "source")]
        ai_files = sorted((ROOT / 'ai/assistant').rglob('*.py')) + [ROOT / 'ai/requirements.txt']
        ai_hash = hashlib.sha256('\n'.join(p.relative_to(ROOT).as_posix() + ':' + digest(p)
                                           for p in ai_files).encode()).hexdigest()
        report["assistant_widgets_with_local_models_verified"] = (
            assistant.get("source_files") == {p.relative_to(ROOT).as_posix(): digest(p) for p in files}
            and assistant.get("ai_source_fingerprint") == ai_hash
            and all(p.is_file() for p in captures)
            and assistant.get("captures") == {p.relative_to(ROOT).as_posix(): digest(p) for p in captures}
            and assistant.get("actual_model_questions") == 2
            and assistant.get("indexed_768d_chunks", 0) > 0
            and all(assistant.get(k) is True for k in (
                "uploaded_reviewed_indexed_published_via_flutter", "unpublished_denied_to_viewer",
                "actual_hybrid_with_citation", "flutter_archive_reopen_delete_verified",
                "chat_redacted_on_grant_revoke", "cited_source_opened_and_withdrawn",
                "synthetic_cleanup_verified")))
    monitor_file = ROOT / "output/local-monitoring-verification.json"
    if monitor_file.is_file():
        monitor = json.loads(monitor_file.read_text(encoding="utf-8"))
        monitor_sources = [*client.glob("lib/**/*.dart"), client / "pubspec.lock",
                           client / "live/monitoring_test.dart", ROOT / "tools/live_monitoring_check.py",
                           ROOT / "tools/live_iot_check.py"]
        screens = [ROOT / "output/local-monitoring" / (name + ".png")
                   for name in ("live", "stopped", "history", "ppg")]
        report["monitoring_widgets_with_local_simulator_verified"] = (
            monitor.get("source_files") == {p.relative_to(ROOT).as_posix(): digest(p) for p in monitor_sources}
            and all(p.is_file() for p in screens)
            and monitor.get("captures") == {p.relative_to(ROOT).as_posix(): digest(p) for p in screens}
            and monitor.get("flutter_distinct_live_wss_samples_minimum", 0) >= 6
            and all(monitor.get(k) is True for k in (
                "flutter_start_stop_acknowledged", "flutter_live_values_cleared_on_stop",
                "flutter_history_and_red_ir_verified", "flutter_unassignment_verified",
                "fixture_cleanup_verified", "synthetic_data_only")))
    live_family = ROOT / "output/local-family-verification.json"
    if live_family.is_file():
        family = json.loads(live_family.read_text(encoding="utf-8"))
        files = [*client.glob("lib/**/*.dart"), client / "pubspec.lock",
                 client / "live/family_test.dart", ROOT / "tools/live_family_check.py"]
        report["family_widgets_with_local_backend_verified"] = (
            family.get("source_files") == {p.relative_to(ROOT).as_posix(): digest(p) for p in files}
            and family.get("actual_flutter_widget_https_postgresql") is True
            and family.get("grant_audit_verified") is True
            and family.get("viewer_grant_revoked") is True
            and family.get("viewer_left") is True
            and family.get("active_synthetic_sessions") == 0)
    live_history = ROOT / "output/local-history-verification.json"
    if live_history.is_file():
        history = json.loads(live_history.read_text(encoding="utf-8"))
        expected_sources = [*client.glob("lib/**/*.dart"), client / "pubspec.lock",
                            client / "tool/enrollment_qr.dart", client / "live/device_claim_test.dart",
                            client / "live/history_test.dart", ROOT / "tools/live_history_check.py"]
        current = {p.relative_to(ROOT).as_posix(): digest(p) for p in expected_sources}
        report["history_widget_with_local_backend_verified"] = (
            history.get("source_files") == current
            and history.get("actual_flutter_widget_https_postgresql_mqtt") is True
            and history.get("synthetic_session_device_and_broker_cleanup_verified") is True
            and history.get("page_sizes") == [50, 2, 50]
            and history.get("seven_day_filter") is True)
        report["qr_claim_and_assignment_with_local_backend_verified"] = (
            report["history_widget_with_local_backend_verified"]
            and history.get("actual_qr_png_generated_decoded_claimed") is True
            and history.get("actual_claim_replay_http_409") is True
            and history.get("actual_flutter_assignment_verified") is True)
        report["alerts_and_in_app_ack_with_local_backend_verified"] = (
            report["history_widget_with_local_backend_verified"]
            and history.get("alert_detail_and_clear_reason") is True
            and history.get("in_app_read_acknowledged") is True
            and history.get("synthetic_rule_created_and_disabled") is True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Dart analyzer clean. {report['passed_tests']} tests passed. Windows release={built}, native QA={native}, Windows picker={report['windows_native_picker_verified']}. Android remains unverified.")


if __name__ == "__main__":
    main()
