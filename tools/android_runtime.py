"""Project-owned headless Android emulator for testing the exported local APK."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SDK = ROOT/".tools/android-sdk"
AVD_HOME = ROOT/".tools/android-avd"
NAME = "family_health_"+hashlib.sha256(str(ROOT).encode()).hexdigest()[:8]+"_api30"
AVD = AVD_HOME/(NAME+".avd")
RUNTIME = ROOT/".runtime/android-emulator"
STATE = RUNTIME/"state.json"
OUT = ROOT/"output/android-native"
PACKAGE = "vn.familyhealth.family_health"


def environment():
    java = json.loads((ROOT/".tools/toolchain.json").read_text(encoding="utf-8"))["java_home"]
    (RUNTIME/"tmp").mkdir(parents=True,exist_ok=True)
    (ROOT/".tools/android-user/emulator").mkdir(parents=True,exist_ok=True)
    return dict(os.environ,JAVA_HOME=java,ANDROID_HOME=str(SDK),ANDROID_SDK_ROOT=str(SDK),
                ANDROID_USER_HOME=str(ROOT/".tools/android-user"),ANDROID_AVD_HOME=str(AVD_HOME),
                ANDROID_EMULATOR_HOME=str(ROOT/".tools/android-user/emulator"),
                TEMP=str(RUNTIME/"tmp"),TMP=str(RUNTIME/"tmp"))


def execute(command, *, binary=False, check=True, timeout=60, input=None):
    return subprocess.run(command,cwd=ROOT,env=environment(),capture_output=True,
                          text=not binary,encoding=None if binary else "utf-8",
                          errors=None if binary else "replace",check=check,timeout=timeout,input=input,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))


def save(**changes):
    data = json.loads(STATE.read_text(encoding="utf-8")) if STATE.is_file() else {}
    data.update(changes)
    STATE.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    return data


def adb(*arguments, binary=False, check=True, timeout=60):
    state = json.loads(STATE.read_text(encoding="utf-8"))
    return execute([str(SDK/"platform-tools/adb.exe"),"-s",state["serial"],*arguments],
                   binary=binary,check=check,timeout=timeout)


def owned():
    result = adb("emu","avd","name",check=False,timeout=15)
    if result.returncode != 0 or result.stdout.splitlines()[0:1] != [NAME]:
        raise RuntimeError("ADB target is not the project-owned Android emulator")


def create():
    if AVD_HOME.is_symlink() or not AVD.resolve().is_relative_to(AVD_HOME.resolve()):
        raise RuntimeError("Unexpected project AVD directory")
    AVD_HOME.mkdir(exist_ok=True)
    marker = AVD/"family-health-owner.json"
    if AVD.exists():
        if not marker.is_file() or json.loads(marker.read_text())["root"] != str(ROOT):
            raise RuntimeError("Existing AVD is not owned by this project test")
        return
    env = environment()
    tools = SDK/"cmdline-tools/24.0"
    java = str(Path(env["JAVA_HOME"])/"bin/java.exe")
    result = execute([java,"-Dcom.android.sdkmanager.toolsdir="+str(tools),"-cp",
                      str(tools/"lib/avdmanager-classpath.jar"),"com.android.sdklib.tool.AvdManagerCli",
                      "create","avd","--name",NAME,"--package","system-images;android-30;default;x86_64",
                      "--path",str(AVD),"--device","pixel_2"],input="no\n",check=False,timeout=180)
    (RUNTIME/"avd-create.log").write_text(result.stdout+result.stderr,encoding="utf-8")
    if result.returncode != 0 or not (AVD/"config.ini").is_file():
        raise RuntimeError("AVD creation failed; inspect the project runtime log")
    marker.write_text(json.dumps(dict(root=str(ROOT),name=NAME,image="AOSP API 30 x86_64")),encoding="utf-8")


def start():
    import msvcrt
    RUNTIME.mkdir(exist_ok=True)
    with (RUNTIME/"operator.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        create()
        port = None
        for candidate in range(5620,5682,2):
            try:
                with socket.socket() as first,socket.socket() as second:
                    first.bind(("127.0.0.1",candidate))
                    second.bind(("127.0.0.1",candidate+1))
                port = candidate
                break
            except OSError:
                continue
        if port is None:
            raise RuntimeError("No free emulator test port")
        command = [str(SDK/"emulator/emulator.exe"),"-avd",NAME,"-port",str(port),
                   "-no-window","-no-audio","-no-boot-anim","-no-snapshot", "-memory","2048",
                   "-cores","2","-accel","on","-gpu","swiftshader"]
        save(started_at=datetime.now(timezone.utc).isoformat(),avd=NAME,avd_path=str(AVD),
             serial="emulator-"+str(port),command=command,guest_memory_mib=2048,
             windows_features_changed=False,boot_complete=False,apk_install_verified=False)
        print("Starting project-owned headless Android emulator",flush=True)
        with (RUNTIME/"emulator.log").open("wb") as log:
            process = subprocess.Popen(command,cwd=ROOT,env=environment(),stdout=log,stderr=subprocess.STDOUT,
                                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            save(launcher_pid=process.pid)
            code = process.wait()
        save(launcher_exit_code=code,launcher_ended_at=datetime.now(timezone.utc).isoformat())
        print("Emulator launcher exited",code,flush=True)


def status():
    state = json.loads(STATE.read_text(encoding="utf-8"))
    result = adb("get-state",check=False,timeout=15)
    boot = adb("shell","getprop","sys.boot_completed",check=False,timeout=15) if result.returncode == 0 else None
    ready = boot is not None and boot.returncode == 0 and boot.stdout.strip() == "1"
    if ready:
        owned()
        save(boot_complete=True,boot_checked_at=datetime.now(timezone.utc).isoformat())
    print(json.dumps(dict(avd=NAME,adb_state=result.stdout.strip(),boot_complete=ready,
                          serial=state["serial"])),flush=True)


def install():
    owned()
    report = json.loads((ROOT/"output/android-apk-verification.json").read_text(encoding="utf-8"))
    apk = ROOT/"output"/report["file"]
    with apk.open("rb") as stream:
        digest = hashlib.file_digest(stream,"sha256").hexdigest()
    if report["package"] != PACKAGE or digest != report["sha256"]:
        raise RuntimeError("Exported local APK does not match its verification report")
    result = adb("install","-r",str(apk),timeout=180)
    if "Success" not in result.stdout:
        raise RuntimeError("APK installation did not report success")
    adb("reverse","tcp:8443","tcp:8443")
    launched = adb("shell","am","start","-W","-n",PACKAGE+"/.MainActivity",timeout=120)
    if "Status: ok" not in launched.stdout:
        raise RuntimeError("Android activity launch did not report success")
    pid = adb("shell","pidof",PACKAGE).stdout.strip()
    if not re.fullmatch(r"[0-9 ]+",pid):
        raise RuntimeError("Android application process is not running")
    data = dict(checked_at=datetime.now(timezone.utc).isoformat(),device_kind="emulator",avd=NAME,
                android_api_level=int(adb("shell","getprop","ro.build.version.sdk").stdout.strip()),
                cpu_abi=adb("shell","getprop","ro.product.cpu.abi").stdout.strip(),
                apk=report["file"],apk_sha256=digest,package=PACKAGE,app_pid=pid,
                apk_install_verified=True,activity_launch_verified=True,adb_reverse_8443_configured=True,
                physical_phone_tested=False,login_workflow_verified=False,
                actual_push_delivery_verified=False,complete_system=False)
    OUT.mkdir(exist_ok=True)
    (OUT/"installation.json").write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    save(apk_install_verified=True,app_pid=pid)
    print(json.dumps(data),flush=True)


def capture(name):
    owned()
    OUT.mkdir(exist_ok=True)
    remote_xml = "/sdcard/family-health-"+uuid.uuid4().hex+".xml"
    adb("shell","uiautomator","dump",remote_xml,check=False,timeout=45)
    tree = adb("exec-out","cat",remote_xml,check=False).stdout
    destination_xml = OUT/(name+".xml")
    if tree.strip().startswith("<?xml"):
        doc = ET.fromstring(tree)
        for node in doc.iter("node"):
            if node.get("password") == "true":
                node.set("text","<hidden>")
        destination_xml.write_bytes(ET.tostring(doc,encoding="utf-8"))
    else:
        destination_xml.unlink(missing_ok=True)
    png = adb("exec-out","screencap","-p",binary=True).stdout
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("Android screen capture is not a PNG")
    (OUT/(name+".png")).write_bytes(png)
    print("Android screen",str(OUT/(name+".png")),flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("start","status","install","capture","stop"))
    parser.add_argument("--name",default="first-frame")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9_-]{1,60}",args.name):
        raise ValueError("Use a simple screenshot name")
    if args.action == "start": start()
    elif args.action == "status": status()
    elif args.action == "install": install()
    elif args.action == "capture": capture(args.name)
    else:
        owned()
        print(adb("emu","kill").stdout)


if __name__ == "__main__":
    main()
