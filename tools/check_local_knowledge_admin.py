"""Check the project-local CLI on a new synthetic user and audit final cleanup."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import uuid

from live_ai_check import request, user, operator
import local_database as database
from local_knowledge_admin import normalize

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/local-knowledge-admin.ps1"


def main():
    for invalid in ("", "a@b\nbad", "-Mode@example.test", "abc", "a@@example.test"):
        try:
            normalize(invalid)
        except ValueError:
            continue
        raise RuntimeError("Accepted invalid address")
    test = user()
    token = test["token"]
    uid = str(uuid.UUID(test["id"]))

    def active():
        return request("GET","/api/auth/me",token)["knowledge_admin"]

    def call(mode=None,missing=False):
        email = (uuid.uuid4().hex+"@example.test" if missing else test["email"].upper())
        args = ["powershell.exe","-NoProfile","-File",SCRIPT,"-Email",email]
        if mode:
            args.extend(["-Mode",mode])
        result = subprocess.run(args,cwd=ROOT,stdin=subprocess.DEVNULL,capture_output=True,
                                timeout=140,creationflags=subprocess.CREATE_NO_WINDOW)
        if missing:
            if result.returncode == 0 or b"No registered local account" not in result.stderr+result.stdout:
                raise RuntimeError("Expected missing account rejection")
            return
        if result.returncode:
            raise RuntimeError("Local operator failed in "+str(mode))
        return json.loads(result.stdout)

    try:
        call("grant",missing=True)
        if active() or call() != {"knowledge_admin":False,"changed":False}:
            raise RuntimeError("Status changed role")
        print("PASS missing account denied and status read only",flush=True)
        for action in ["grant","revoke"]:
            enabled = action == "grant"
            result = call(action)
            if (result != {"changed":True,"operator_audit_verified":True,"knowledge_admin":enabled}
                    or active()!=enabled or call(action) != {"changed":False,"knowledge_admin":enabled}):
                raise RuntimeError("Role, audit or idempotence mismatch")
            print("PASS "+action+" and idempotent repeat",flush=True)
    finally:
        try:
            if active():
                operator(test["email"],"revoke")
        finally:
            request("POST","/api/auth/logout",token,expected=204)
    audit = database.sql(database.load(),f"""SELECT knowledge_admin,
       (SELECT count(*) FROM auth_sessions WHERE user_id='{uid}' AND revoked_at IS NULL),
       (SELECT count(*) FROM audit_logs WHERE target_id='{uid}' AND actor_user_id IS NULL
          AND action IN ('KNOWLEDGE_ADMIN_GRANTED','KNOWLEDGE_ADMIN_REVOKED'))
       FROM user_accounts WHERE user_id='{uid}';""","family_health",app=True)
    if audit!="f|0|2":
        raise RuntimeError("Unexpected synthetic cleanup state")
    files = [Path(__file__), SCRIPT, ROOT / "tools/local_knowledge_admin.py",ROOT / "scripts/knowledge-admin.ps1"]
    report = {"generated_at":datetime.now(timezone.utc).isoformat(),
              "source_files":{p.relative_to(ROOT).as_posix():sha256(p.read_bytes()).hexdigest() for p in files},
              "synthetic_accounts":1,"active_sessions":0,"admin_retained":False,"operator_audits":2,
              "status_read_only":True,"repeat_idempotent":True,"unknown_user_denied":True,
              "real_accounts_changed":False}
    (ROOT/"output/local-knowledge-operator.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print("PASS clean role, session and two audit entries")


if __name__=="__main__":
    main()
