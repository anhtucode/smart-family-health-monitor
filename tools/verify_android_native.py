"""Bind native Android UI evidence to the exported APK and its synthetic PostgreSQL fixture."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import re
import xml.etree.ElementTree as ET
import zipfile

import android_runtime as device
import local_backend as backend
import local_database as database


def require(value,message):
    if not value:
        raise RuntimeError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def labels(name):
    path = device.OUT/(name+".xml")
    tree = ET.fromstring(path.read_bytes())
    return "\n".join((node.get("text","")+"\n"+node.get("content-desc","")) for node in tree.iter("node"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase",choices=("first-logout","relogin","final-logout"),required=True)
    args = parser.parse_args()
    device.owned()
    fixture_path = device.RUNTIME/"test-account.json"
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    email = fixture["email"]
    require(re.fullmatch(r"android-native-[a-f0-9]{12}@example\.test",email),"Unexpected fixture email")
    query = """SELECT json_build_object(
      'user_id',u.user_id,'display_name',u.display_name,'knowledge_admin',u.knowledge_admin,
      'total_sessions',(SELECT count(*) FROM auth_sessions s WHERE s.user_id=u.user_id),
      'revoked_sessions',(SELECT count(*) FROM auth_sessions s WHERE s.user_id=u.user_id AND s.revoked_at IS NOT NULL),
      'active_sessions',(SELECT count(*) FROM auth_sessions s WHERE s.user_id=u.user_id AND s.revoked_at IS NULL AND s.expires_at>now()),
      'profiles',(SELECT COALESCE(json_agg(json_build_object('profile_id',p.profile_id,'full_name',p.full_name,'manager_grant_status',m.status)),'[]'::json)
        FROM health_profiles p JOIN profile_manager_grants m ON m.profile_id=p.profile_id
        WHERE m.manager_user_id=u.user_id AND m.status='ACTIVE'))::text
      FROM user_accounts u WHERE u.email='"""+email+"';"
    data = json.loads(database.sql(database.load(),query,"family_health",app=True))
    require(data["display_name"] == "Android Native Verified" and not data["knowledge_admin"],
            "Native account update or default privilege did not persist")
    require(len(data["profiles"]) == 1 and data["profiles"][0]["full_name"] == "Android Native Profile" and
            data["profiles"][0]["manager_grant_status"] == "ACTIVE","Native profile owner grant missing")
    expected = {"first-logout":(1,1,0),"relogin":(2,1,1),"final-logout":(2,2,0)}[args.phase]
    require(tuple(data[name] for name in ("total_sessions","revoked_sessions","active_sessions")) == expected,
            "Native authentication session counts differ from the observed workflow")
    require("Hồ sơ sức khỏe" in labels("registration-result") and
            "Android Native Profile" in labels("profile-created") and
            "Android Native Verified" in labels("account-updated") and
            "Đăng nhập" in labels("logout-login"),"Native UI evidence missing")
    if args.phase in ("relogin","final-logout"):
        require("Android Native Profile" in labels("relogin-result"),"Persisted profile not visible after native login")
    if args.phase == "final-logout":
        require("Đăng nhập" in labels("final-logout"),"Final native logout was not captured")
    installed = json.loads((device.OUT/"installation.json").read_text(encoding="utf-8"))
    apk_report = json.loads((device.ROOT/"output/android-apk-verification.json").read_text(encoding="utf-8"))
    apk = device.ROOT/"output"/apk_report["file"]
    require(digest(apk) == installed["apk_sha256"] == apk_report["sha256"],"Native APK differs from verified build")
    with zipfile.ZipFile(apk) as archive:
        require(archive.read("assets/flutter_assets/assets/local-ca.pem") == backend.CA.read_bytes(),
                "Native APK CA differs from the tested backend")
    process = backend.record()
    artifact = json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))
    require(process is not None and backend.health() and artifact["process"] == process,
            "Native tests are not bound to the currently healthy backend artifact")
    screens = {path.name:digest(path) for path in device.OUT.iterdir() if path.suffix in (".png",".xml")}
    report = dict(checked_at=datetime.now(timezone.utc).isoformat(),phase=args.phase,
                  device_kind="emulator",android_api_level=installed["android_api_level"],
                  cpu_abi=installed["cpu_abi"],avd=device.NAME,apk=apk.name,apk_sha256=digest(apk),
                  backend_jar_sha256=artifact["sha256"],https_backend_verified=True,
                  native_registration_verified=True,native_profile_create_verified=True,
                  native_account_name_update_verified=True,native_first_logout_verified=True,
                  native_relogin_with_persisted_profile_verified=args.phase != "first-logout",
                  all_test_sessions_revoked=data["active_sessions"] == 0,
                  postgres=data,screenshot_and_ui_hashes=screens,physical_phone_tested=False,
                  native_iot_workflow_verified=False,native_ai_rag_workflow_verified=False,
                  actual_push_delivery_verified=False,real_cloud_contact_verified=False,complete_system=False)
    name = "android-native-"+args.phase+".json"
    (device.ROOT/"output"/name).write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    fixture.update(user_id=data["user_id"],profile_id=data["profiles"][0]["profile_id"])
    fixture_path.write_text(json.dumps(fixture,indent=2)+"\n",encoding="utf-8")
    print("PASS native Android",args.phase,"PostgreSQL user/profile/manager and authentication sessions",expected)


if __name__ == "__main__":
    main()
