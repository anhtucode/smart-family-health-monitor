"""Run the existing knowledge management operator CLI on this project only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import uuid

import local_backend as backend
import local_database as database

ROOT = Path(__file__).resolve().parents[1]


def normalize(value):
    address = value.strip().lower()
    if (len(address) > 254 or address.count("@") != 1 or
            not all(address.split("@")) or address.startswith("-") or
            any(c.isspace() or not c.isprintable() for c in address)):
        raise ValueError("Invalid account email")
    return address


def execute(address, action):
    address = normalize(address)
    if action not in ("status", "grant", "revoke"):
        raise ValueError("Unknown operator action")
    if not database.running() or not backend.record() or not backend.health():
        raise RuntimeError("Start the project services first")
    config = database.load()

    def query(statement):
        return database.sql(config, statement, "family_health", app=True)

    # Only hexadecimal bytes enter SQL. The database chooses the exact account.
    encoded = address.encode("utf-8").hex()
    def account():
        row = query("SELECT user_id,knowledge_admin FROM user_accounts WHERE "
                    f"email=convert_from(decode('{encoded}','hex'),'UTF8');")
        if not row:
            raise ValueError("No registered local account matches this email")
        uid, flag = row.split("|")
        if flag not in ("t", "f"):
            raise RuntimeError("Invalid account state")
        return str(uuid.UUID(uid)), flag == "t"

    user, enabled = account()
    desired = action == "grant"
    if action == "status" or enabled == desired:
        return {"knowledge_admin":enabled, "changed":False}
    artifact = json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))
    if hashlib.sha256(backend.JAR.read_bytes()).hexdigest() != artifact["sha256"]:
        raise RuntimeError("Running Backend and packaged CLI differ")
    audit_action = "KNOWLEDGE_ADMIN_GRANTED" if desired else "KNOWLEDGE_ADMIN_REVOKED"
    def count():
        return int(query(f"""SELECT count(*) FROM audit_logs WHERE target_id='{user}'
                      AND actor_user_id IS NULL AND target_type='USER_ACCOUNT' AND action='{audit_action}';"""))
    previous = count()
    allowed = {"SYSTEMROOT","WINDIR","TEMP","TMP","PATH","COMSPEC","PATHEXT","USERPROFILE",
               "APPDATA","LOCALAPPDATA","PROGRAMDATA","PROCESSOR_ARCHITECTURE","NUMBER_OF_PROCESSORS"}
    env = {k:v for k,v in os.environ.items() if k.upper() in allowed}
    env.update(DATABASE_URL=f"jdbc:postgresql://127.0.0.1:{config['port']}/family_health",
               DATABASE_USER="family_health", DATABASE_PASSWORD=config["app_password"],
               SERVER_ADDRESS="127.0.0.1", AI_ENABLED="false", MQTT_ENABLED="false",
               SPRING_FLYWAY_ENABLED="false")
    with (backend.PRIVATE / "knowledge-operator.log").open("ab") as log:
        result = subprocess.run(["powershell.exe","-NoProfile","-File",ROOT / "scripts/knowledge-admin.ps1",
                                 "-Email",address,"-Mode",action],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,
                                stdout=log,stderr=subprocess.STDOUT,timeout=100,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode or account() != (user,desired) or count() != previous+1:
        raise RuntimeError("Check local role status and private audit before retrying")
    return {"knowledge_admin":desired, "changed":True, "operator_audit_verified":True}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["status","grant","revoke"])
    parser.add_argument("--email",required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(execute(args.email,args.mode)))
    except (ValueError,RuntimeError) as exc:
        raise SystemExit(str(exc))
    except (OSError,subprocess.SubprocessError):
        raise SystemExit("Operator unavailable. Check local services and role status.")
