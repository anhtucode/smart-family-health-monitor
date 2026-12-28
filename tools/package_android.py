"""Verify and export the debug APK built from the complete Android source snapshot."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

import prepare_android_build as source
import android_profile as config

ROOT = source.ROOT
OUT = ROOT / "output"


def ensure(value, message):
    if not value:
        raise RuntimeError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    record = json.loads(source.POINTER.read_text(encoding="utf-8"))
    folder = (ROOT / record["path"]).resolve()
    ensure(folder.is_relative_to(source.PARENT.resolve()), "Snapshot escaped Android runtime")
    current = {p.relative_to(source.CLIENT).as_posix():sha(p) for p in source.sources()}
    ensure(current == record["source_files"], "Sources changed after Android snapshot preparation")
    checked = {**current,**record["generated_files"]}
    # Flutter writes build mode/version and Java-escapes Windows paths here.
    # Validate those values separately instead of treating its normal rewrite as a source change.
    checked.pop("android/local.properties")
    for name,expected in checked.items():
        ensure(sha(folder/name) == expected, "Snapshot changed: "+name)
    sdk = json.loads((ROOT/".tools/android-toolchain.json").read_text(encoding="utf-8"))
    sdk_path = Path(sdk["sdk_path"]).resolve()
    ensure(sdk_path == (ROOT/".tools/android-sdk").resolve(), "Unexpected Android SDK path")
    properties = config.local_properties(folder/"android/local.properties",sdk_path,
                                         record["flutter_sdk_path"],built=True)
    build_tools = sdk_path/"build-tools"/sdk["packages"]["build-tools;36.0.0"]
    apk = folder/"build/app/outputs/flutter-apk/app-debug.apk"
    ensure(apk.is_file(), "Build the debug APK before packaging")
    settings = config.profile()
    receipt_path = folder/"android-build-receipt.json"
    receipt_verified = receipt_path.is_file()
    if receipt_verified:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        settings = receipt["profile"]
        ensure(set(settings) == {"origin","mode","project_ca_loaded","verification_only"}
               and type(settings["project_ca_loaded"]) is bool and type(settings["verification_only"]) is bool,
               "Invalid Android profile in build receipt")
        ensure(settings == config.profile(settings["origin"] if settings["mode"] == "server" else None,
                                          settings["project_ca_loaded"],settings["verification_only"]),
               "Android build receipt profile is inconsistent")
        ensure(receipt["snapshot"] == record["path"] and
               receipt["source_fingerprint"] == record["source_fingerprint"] and
               receipt["artifact_sha256"] == sha(apk) and receipt["flutter_exit_code"] == 0 and
               receipt["defines"] == config.definitions(settings) and
               receipt["command"] == config.build_command(ROOT,folder,record["firebase_push_configured"],settings),
               "APK, source or build flags differ from the build receipt")
    java = json.loads((ROOT/".tools/toolchain.json").read_text(encoding="utf-8"))["java_home"]
    env = dict(os.environ,JAVA_HOME=java)
    env["PATH"] = str(Path(java)/"bin")+os.pathsep+env.get("PATH","")
    def run(*args):
        return subprocess.run(args,env=env,cwd=folder,check=True,capture_output=True,
                              text=True,encoding="utf-8",errors="replace",timeout=120).stdout
    run(str(build_tools/"apksigner.bat"),"verify","--verbose",str(apk))
    badging = run(str(build_tools/"aapt2.exe"),"dump","badging",str(apk))
    package = re.search(r"^package: name='([^']+)' versionCode='([^']+)' versionName='([^']+)'",badging,re.M)
    ensure(package and package[1] == "vn.familyhealth.family_health", "Unexpected application ID")
    ensure(package[2] == properties["flutter.versionCode"] and package[3] == properties["flutter.versionName"],
           "APK version differs from Flutter build properties")
    ensure("launchable-activity:" in badging, "APK has no launcher activity")
    minimum = re.search(r"^(?:minSdkVersion|sdkVersion):'(\d+)'",badging,re.M)
    target = re.search(r"^targetSdkVersion:'(\d+)'",badging,re.M)
    ensure(minimum and target, "Missing Android version requirements")
    permissions = re.findall(r"^uses-permission: name='([^']+)'",badging,re.M)
    ensure({"android.permission.INTERNET","android.permission.POST_NOTIFICATIONS"} <= set(permissions),
           "Required network or notification permission missing")
    with zipfile.ZipFile(apk) as archive:
        names = archive.namelist()
        abis = sorted({n.split('/')[1] for n in names if n.startswith("lib/") and n.count('/') == 2})
        ensure("arm64-v8a" in abis and set(abis) <= {"arm64-v8a","armeabi-v7a","x86_64"},
               "APK is missing the Android phone architecture or has an unexpected ABI")
        ca = archive.read("assets/flutter_assets/assets/local-ca.pem")
        ensure(ca == (source.CLIENT/"assets/local-ca.pem").read_bytes(), "Public project CA differs")
        ensure(not any(n.lower().endswith((".key",".pfx",".p12",".keystore",".jks")) for n in names),
               "Unexpected private key file in APK")
    apk_name,report_name = config.output_names(settings)
    destination = OUT/apk_name
    with tempfile.NamedTemporaryFile(dir=OUT,suffix=".apk",delete=False) as staged:
        with apk.open("rb") as original:
            shutil.copyfileobj(original,staged)
        staging = Path(staged.name)
    staging.replace(destination)
    digest = sha(destination)
    ensure(digest == sha(apk), "Exported APK differs from the signed build artifact")
    destination.with_suffix(".apk.sha256").write_text(digest+"  "+destination.name+"\n",encoding="utf-8")
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(),file=destination.name,
                  sha256=digest,bytes=destination.stat().st_size,package=package[1],
                  version_code=package[2],version_name=package[3],min_sdk=int(minimum[1]),
                  target_sdk=int(target[1]),native_abis=abis,permissions=sorted(permissions),
                  source_fingerprint=record["source_fingerprint"],source_files_verified=len(current),
                  generated_files_hash_verified=len(record["generated_files"])-1,
                  flutter_build_properties_verified=True,snapshot=record["path"],
                  signature_verified=True,debug_build=True,public_project_ca_verified=True,
                  configured_api_origin=settings["origin"],api_runtime_verified=False,
                  project_ca_loaded=settings["project_ca_loaded"],
                  trust_source="system-and-project" if settings["project_ca_loaded"] else "system",
                  build_receipt_verified=receipt_verified,separate_server_build=settings["mode"] == "server",
                  verification_only=settings["verification_only"],
                  firebase_push_configured=record["firebase_push_configured"],
                  sdk_packages=sdk["packages"],apk_built=True,native_ui_tested=False,
                  installed_on_phone=False,actual_push_delivery_verified=False,complete_system=False)
    (OUT/report_name).write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(destination.name,"signature and manifest verified;",len(current),"source files;",digest)


if __name__ == "__main__":
    main()
