"""Build an Android APK with explicit API settings and an artifact-bound receipt."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

import android_profile as config
import package_android as packaging

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin",type=config.origin)
    parser.add_argument("--trust-project-ca",action="store_true")
    parser.add_argument("--verification-only",action="store_true")
    parser.add_argument("--firebase-config",type=Path)
    parser.add_argument("--plan",action="store_true")
    args = parser.parse_args()
    settings = config.profile(args.origin,args.trust_project_ca,args.verification_only)
    if args.plan:
        print(json.dumps(dict(profile=settings,defines=config.definitions(settings),
                              outputs=config.output_names(settings)),indent=2))
        return
    import msvcrt
    with (ROOT/".runtime/android-operator.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        prepare = [sys.executable,str(ROOT/"tools/prepare_android_build.py")]
        if args.firebase_config:
            prepare += ["--firebase-config",str(args.firebase_config.resolve())]
        subprocess.run(prepare,cwd=ROOT,check=True)
        state = json.loads((ROOT/".runtime/android-build-current.json").read_text(encoding="utf-8"))
        folder = (ROOT/state["path"]).resolve()
        if not folder.is_relative_to((ROOT/".runtime/android-build").resolve()):
            raise ValueError("Unexpected Android build folder")
        command = config.build_command(ROOT,folder,state["firebase_push_configured"],settings)
        subprocess.run(command,cwd=folder,check=True)
        apk = folder/"build/app/outputs/flutter-apk/app-debug.apk"
        receipt = dict(generated_at=datetime.now(timezone.utc).isoformat(),profile=settings,
                       snapshot=state["path"],source_fingerprint=state["source_fingerprint"],
                       artifact_sha256=packaging.sha(apk),command=command,
                       defines=config.definitions(settings),flutter_exit_code=0)
        (folder/"android-build-receipt.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
        packaging.main()


if __name__ == "__main__":
    main()
