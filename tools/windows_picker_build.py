"""Build a separate native picker test snapshot without modifying the app."""
import hashlib
import json
from pathlib import Path
import tempfile

import local_backend as backend
import windows_release as win
from windows_evidence import verified_windows


def build_inputs():
    paths = [win.REPORT, win.WIN / "picker_check.dart", win.WIN / "monitor_check.dart",
             win.WIN / "native_check.dart", Path(__file__)]
    return {p.relative_to(win.ROOT).as_posix(): win.digest(p) for p in paths}


def build():
    release = json.loads(win.REPORT.read_text(encoding="utf-8"))
    jar = json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))["sha256"]
    if verified_windows(jar) != (True, True):
        raise RuntimeError("Rebuild and verify the Windows app and test forms first")
    inputs = build_inputs()
    root = backend.PRIVATE / "picker-tests"
    root.mkdir(exist_ok=True)
    if root.resolve().parent != backend.PRIVATE.resolve():
        raise RuntimeError("Unsafe test path")
    key = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
    manifest = root / (key + ".json")
    if not manifest.exists():
        folder = Path(tempfile.mkdtemp(dir=root, prefix="build-"))
        print("Building the picker test entry point", flush=True)
        win.assemble("windows/picker_check.dart", folder)
        if (win.inventory(folder / "flutter_assets") !=
                win.inventory(win.OUT / release["folder"] / "data/flutter_assets") or
                build_inputs() != inputs):
            raise RuntimeError("Unexpected test assets or source changed")
        record = {"directory": folder.name, "sha256": win.digest(folder / "windows/app.so")}
        with manifest.open("x", encoding="utf-8") as out:
            json.dump(record, out)
    entry = json.loads(manifest.read_text(encoding="utf-8"))
    snapshot = (root / entry["directory"] / "windows/app.so").resolve()
    if (not snapshot.is_relative_to(root.resolve()) or win.digest(snapshot) != entry["sha256"]
            or entry["sha256"] == release["artifacts"]["data/app.so"]):
        raise RuntimeError("Unexpected test snapshot")
    return root, win.OUT / release["folder"], snapshot


if __name__ == "__main__":
    build()
    print("Verified separate picker assembly, release package and Flutter assets.")
