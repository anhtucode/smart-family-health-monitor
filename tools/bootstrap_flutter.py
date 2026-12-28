"""Install the pinned official Flutter SDK inside this project; no global PATH changes."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
import urllib.request
import uuid
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools"
PIN = json.loads((ROOT / "tools/flutter-sdk.json").read_text(encoding="utf-8"))


def checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inside(path: Path, root: Path) -> Path:
    resolved = path.resolve()
    if not resolved.is_relative_to(root.resolve()) or resolved == root.resolve():
        raise RuntimeError("Unsafe SDK path")
    return resolved


def main() -> None:
    TOOLS.mkdir(exist_ok=True)
    sdk = inside(TOOLS / "flutter", TOOLS)
    lock = TOOLS / "flutter-toolchain.json"
    if lock.is_file():
        existing = json.loads(lock.read_text(encoding="utf-8"))
        if existing.get("sha256") != PIN["sha256"]:
            raise SystemExit("Another SDK is present. Inspect .tools/flutter before changing versions.")
        installed = inside(Path(existing["sdk"]), TOOLS)
        if (installed / "bin/flutter.bat").is_file():
            print(f"Flutter {existing['version']} already installed at {installed}")
            return
    if sdk.exists():
        raise SystemExit("An unverified .tools/flutter directory exists; inspect it before proceeding.")
    if shutil.disk_usage(TOOLS).free < 8 * 1024**3:
        raise SystemExit("Need at least 8 GiB free for the Flutter archive and extraction.")
    request = urllib.request.Request(PIN["manifest_url"], headers={"User-Agent": "SmartFamilyHealth-Bootstrap/1"})
    with urllib.request.urlopen(request, timeout=60) as response:
        manifest = json.load(response)
    matches = [r for r in manifest["releases"] if r["version"] == PIN["version"] and r.get("dart_sdk_arch", "x64") == "x64" and r["channel"] == "stable"]
    if not matches or matches[0]["sha256"] != PIN["sha256"] or matches[0]["hash"] != PIN["revision"]:
        raise SystemExit("Pinned release does not match the official manifest.")
    archive = inside(TOOLS / f"flutter-windows-{PIN['version']}.zip", TOOLS)
    if not archive.exists():
        partial = inside(archive.with_suffix(".part"), TOOLS)
        print(f"Downloading official Flutter {PIN['version']} into .tools (large archive)", flush=True)
        request = urllib.request.Request(PIN["archive_url"], headers={"User-Agent": "SmartFamilyHealth-Bootstrap/1"})
        with urllib.request.urlopen(request, timeout=120) as response, partial.open("wb") as output:
            shutil.copyfileobj(response, output, 4 * 1024 * 1024)
        if checksum(partial) != PIN["sha256"]:
            raise SystemExit("Flutter archive checksum mismatch. The .part file was retained for inspection.")
        partial.replace(archive)
    if checksum(archive) != PIN["sha256"]:
        raise SystemExit("Cached Flutter archive checksum mismatch.")
    if len(sys.argv) == 3 and sys.argv[1] == "--recover-extracted":
        source = inside(Path(sys.argv[2]), TOOLS)
        print("Verifying every extracted file against the checked archive", flush=True)
        with zipfile.ZipFile(archive) as zipped:
            for member in zipped.infolist():
                # Git metadata is local repository state, not executable SDK payload.
                # Windows workspace managers may rewrite its config after extraction.
                if member.filename.startswith("flutter/.git/"):
                    continue
                relative = Path(member.filename).relative_to("flutter")
                target = inside(source / relative, source) if str(relative) != "." else source
                if member.is_dir():
                    continue
                extended = "\\\\?\\" + str(target) if os.name == "nt" else str(target)
                crc = 0
                with open(extended, "rb") as extracted:
                    for block in iter(lambda: extracted.read(4 * 1024 * 1024), b""):
                        crc = zlib.crc32(block, crc)
                if crc != member.CRC:
                    raise SystemExit("Extracted SDK differs from its verified archive: " + member.filename)
        lock.write_text(json.dumps({**PIN, "sdk": str(source)}, indent=2) + "\n", encoding="utf-8")
        print(f"Verified Flutter {PIN['version']} registered at {source}", flush=True)
        return
    stage = inside(TOOLS / ("f-unpack-" + uuid.uuid4().hex[:8]), TOOLS)
    stage.mkdir()
    print("Checksum verified; extracting SDK inside .tools", flush=True)
    with zipfile.ZipFile(archive) as zipped:
        for member in zipped.infolist():
            target = inside(stage / member.filename, stage)
            if not member.filename.replace("\\", "/").startswith("flutter/") or stat.S_ISLNK(member.external_attr >> 16):
                raise SystemExit("Unexpected Flutter archive entry")
        # Win32's legacy MAX_PATH can reject SDK benchmark paths during extraction.
        # Extended paths avoid a machine-wide registry change; members were checked above.
        destination = "\\\\?\\" + str(stage) if os.name == "nt" else str(stage)
        zipped.extractall(destination)
    source = inside(stage / "flutter", TOOLS)
    if not (source / "bin/flutter.bat").is_file():
        raise SystemExit("Flutter executable missing from verified archive.")
    # Both resolved move endpoints are explicitly checked inside the project tool directory.
    inside(source, TOOLS)
    inside(sdk, TOOLS)
    try:
        source.rename(sdk)
        stage.rmdir()  # Only removes this empty staging directory, never recursively.
        installed = sdk
    except PermissionError:
        # Some Windows file monitors forbid renaming an extracted SDK tree. Keep the
        # complete verified tree and point the project wrapper at it instead.
        installed = source
    lock.write_text(json.dumps({**PIN, "sdk": str(installed)}, indent=2) + "\n", encoding="utf-8")
    print(f"Flutter {PIN['version']} installed at {installed}; machine PATH unchanged", flush=True)


if __name__ == "__main__":
    main()
