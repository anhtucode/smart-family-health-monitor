"""Compile the server profile on loopback and reject false APK configuration receipts."""
from datetime import datetime, timezone
import copy
import json
from pathlib import Path
import subprocess
import sys

import package_android as packaging

ROOT = packaging.ROOT
OUT = packaging.OUT


def require(value,message):
    if not value:
        raise RuntimeError(message)


def main():
    baseline = {path:packaging.sha(path) for path in
                (OUT/"FamilyHealth-debug.apk",OUT/"android-apk-verification.json",OUT/"windows-release.json")}
    tests = subprocess.run([sys.executable,str(ROOT/"tools/test_android_profile.py")],cwd=ROOT,
                           check=True,capture_output=True,text=True)
    require("Ran 6 tests" in tests.stderr,"Android profile tests did not run")
    subprocess.run(["powershell.exe","-NoProfile","-File",str(ROOT/"scripts/android.ps1"),
                    "-Action","build-debug","-Origin","https://localhost:8443","-VerificationOnly"],
                   cwd=ROOT,check=True,timeout=1800)
    report_path = OUT/"android-server-build-check.json"
    report_hash = packaging.sha(report_path)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    require(report["verification_only"] and report["separate_server_build"] and
            report["build_receipt_verified"] and report["trust_source"] == "system" and
            not report["project_ca_loaded"] and report["configured_api_origin"] == "https://localhost:8443",
            "Server build did not use the intended system CA profile")
    receipt_path = ROOT/report["snapshot"]/"android-build-receipt.json"
    original = receipt_path.read_bytes()
    receipt = json.loads(original)
    cases = []
    changed = copy.deepcopy(receipt)
    changed["profile"]["origin"] = "https://other.example.test"
    cases.append(changed)
    changed = copy.deepcopy(receipt)
    changed["command"].append("--dart-define=API_CA_ASSET=assets/local-ca.pem")
    cases.append(changed)
    changed = copy.deepcopy(receipt)
    changed["artifact_sha256"] = "0"*64
    cases.append(changed)
    try:
        for changed in cases:
            receipt_path.write_text(json.dumps(changed),encoding="utf-8")
            result = subprocess.run([sys.executable,str(ROOT/"tools/package_android.py")],cwd=ROOT,
                                    capture_output=True,text=True,timeout=60)
            require(result.returncode != 0 and "build flags differ from the build receipt" in result.stderr,
                    "Packager accepted a mismatched origin, CA flag or APK hash")
            require(packaging.sha(report_path) == report_hash,"Rejected receipt changed the exported evidence")
    finally:
        receipt_path.write_bytes(original)
    require(all(packaging.sha(path) == expected for path,expected in baseline.items()),
            "Verification build changed existing local APK or Windows package metadata")
    result = dict(generated_at=datetime.now(timezone.utc).isoformat(),profile_tests_passed=6,
                  loopback_compile_check=True,system_ca_profile_compiled=True,
                  build_receipt_and_apk_hash_verified=True,mismatched_receipts_rejected=3,
                  existing_local_apk_and_report_unchanged=True,windows_release_report_unchanged=True,
                  verification_apk=report["file"],verification_apk_sha256=report["sha256"],
                  native_android_ui_verified=False,real_cloud_contact_verified=False,
                  actual_push_delivery_verified=False,complete_system=False)
    (OUT/"android-server-profile-verification.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print("PASS Android server profile compiled; three invalid receipts rejected; local APK and Windows metadata preserved")


if __name__ == "__main__":
    main()
