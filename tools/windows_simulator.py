"""Foreground device for interactive local use. All measurements are synthetic."""
from datetime import datetime, timezone
import argparse
import json
import msvcrt
from pathlib import Path
import subprocess
import time
import uuid

import local_backend as backend
import local_database as db
import local_mqtt as mqtt
from live_iot_check import java, provision, remove_credentials, until

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / ".runtime/local-stack"


def run(check, exercise=None):
    if exercise is not None and not check:
        raise ValueError("Test callbacks require a disposable simulator")
    artifact = json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))
    if not artifact.get("mqtt_enabled") or not mqtt.current() or not backend.health():
        raise RuntimeError("Start the project services first")
    home = PRIVATE / ("sim-check-"+uuid.uuid4().hex if check else "windows-simulator")
    if home.resolve().parent != PRIVATE.resolve() or home.is_symlink() or home.is_junction():
        raise RuntimeError("Unexpected simulator folder")
    home.mkdir(exist_ok=True)
    config = db.load()
    def sql(query):
        return db.sql(config,query,"family_health",app=True)

    export = home / "device.json"
    qr = home / "device.json.claim.png"
    for path in (export,qr):
        if path.is_symlink() or path.resolve().parent != home.resolve():
            raise RuntimeError("Unexpected private path")
    if export.exists():
        device = json.loads(export.read_text(encoding="utf-8"))
    else:
        print("Dang tao cam bien mo phong rieng cho may nay...", flush=True)
        device = provision(export)
    dev = str(uuid.UUID(device["device_id"]))
    sim = device["simulator_config"]
    if (sim["broker_uri"] != "ssl://localhost:"+str(mqtt.PORT) or sim["device_id"] != dev or
        sim["mqtt_password"] != device["mqtt_password"] or Path(sim["ca_file"]).resolve() != backend.CA.resolve()):
        raise RuntimeError("The configuration does not match this local stack")
    state = sql(f"""SELECT CASE WHEN claimed_by IS NOT NULL THEN 'CLAIMED'
        WHEN EXISTS(SELECT 1 FROM device_enrollment_tokens e WHERE e.device_id=d.device_id
                    AND e.claimed_at IS NULL AND e.expires_at>now()) THEN 'READY' ELSE 'EXPIRED' END
        FROM devices d WHERE d.device_id='{dev}' AND serial_number LIKE 'LOCAL-SYNTHETIC-%';""")
    if state not in ("READY","CLAIMED"):
        raise RuntimeError("Device enrollment missing or expired. See docs/windows.md.")
    if state == "READY":
        if not qr.exists():
            subprocess.run(["powershell.exe","-NoProfile","-File",str(ROOT / "scripts/dart.ps1"),
                            "tool/enrollment_qr.dart",str(export)],cwd=ROOT / "client",timeout=90,check=True)
        if not qr.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError("Expected an enrollment QR PNG")
    child = None
    try:
        accounts = mqtt.settings()["accounts"]
        if accounts.get(dev) != device["mqtt_password"]:
            mqtt.enroll(export)
            time.sleep(1)
        def seen():
            return sql(f"""SELECT last_seen_at::text FROM devices WHERE device_id='{dev}'
                     AND connection_state='ONLINE' AND firmware_version='SIMULATOR-SYNTHETIC-1';""")
        previous = seen()
        args = [str(java()),"-Xms32m","-Xmx128m","-Dloader.main=vn.familyhealth.simulator.DeviceSimulator",
                "-cp",str(ROOT / artifact["path"]),"org.springframework.boot.loader.launch.PropertiesLauncher",str(export)]
        with (home / "simulator.log").open("ab") as log:
            child = subprocess.Popen(args,cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,
                                     stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        until(seen,lambda value: bool(value) and value != previous and child.poll() is None,seconds=40)
        print("Cam bien MO PHONG da ket noi MQTT/TLS. Chi dung voi ho so thu.", flush=True)
        if check:
            if state != "READY" or not qr.exists():
                raise RuntimeError("The test token must remain unused")
            if exercise is not None:
                exercise(qr,dev)
            return
        if state == "READY":
            print("Trong ho so thu, chon Quan ly > Chon anh QR. Duong dan rieng:")
            print(qr)
            print("Chi chon tep PNG. Khong chia se thu muc nay.")
        else:
            print("Thiet bi da duoc nhan. Dang nhap tai khoan da nhan thiet bi.")
        print("Giu cua so nay mo. Tat giam sat trong ung dung truoc khi dung cam bien.",flush=True)
        while child.poll() is None:
            input("Nhan Enter de dung cam bien mo phong.\n")
            busy = sql(f"""SELECT count(*) FROM device_assignments a WHERE a.device_id='{dev}' AND (
                EXISTS (SELECT 1 FROM monitoring_sessions s WHERE s.assignment_id=a.assignment_id AND s.state='ACTIVE')
                OR EXISTS (SELECT 1 FROM monitoring_commands c WHERE c.assignment_id=a.assignment_id AND c.state='PENDING'));""")
            if busy == "0":
                break
            print("Hay tat giam sat va doi xac nhan trong ung dung truoc.")
        if child.poll() is not None:
            raise RuntimeError("The simulator process stopped")
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            child.wait(timeout=15)
        if check:
            remove_credentials([dev])
            if dev in mqtt.settings()["accounts"]:
                raise RuntimeError("Temporary broker account not removed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check",action="store_true")
    args = parser.parse_args()
    with (PRIVATE / "windows-simulator.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            raise SystemExit("Cam bien mo phong dang chay trong cua so khac.")
        run(args.check)
    if args.check:
        report = dict(generated_at=datetime.now(timezone.utc).isoformat(),synthetic=True,
                      private_qr_prepared=True,unclaimed=True,mqtt_tls_heartbeat=True,
                      test_broker_account_removed=True,physical_sensor=False)
        (ROOT / "output/windows-simulator-verification.json").write_text(json.dumps(report,indent=2)+"\n")
        print("PASS disposable QR, real simulator heartbeat, test broker account removed")


if __name__ == "__main__":
    main()
