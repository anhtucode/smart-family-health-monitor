"""Build a Windows client for an explicit HTTPS server using the verified runner."""
import argparse
from base64 import b64encode
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlsplit
import uuid

import windows_release as win

REPORT = win.OUT / "windows-server-release.json"


def origin(value):
    try:
        if not value.isascii() or re.search(r"[\s\\?#]", value):
            raise ValueError()
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.path not in ("", "/")):
            raise ValueError()
        host = parsed.hostname
        try:
            ip = ipaddress.ip_address(host)
            host = "[" + str(ip) + "]" if ip.version == 6 else str(ip)
        except ValueError:
            label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
            if len(host) > 253 or not re.fullmatch(rf"{label}(?:\.{label})*", host):
                raise ValueError()
        port = parsed.port
        if port is not None and not 1 <= port <= 65535:
            raise ValueError()
        return "https://" + host + (":" + str(port) if port not in (None,443) else "")
    except (ValueError, AttributeError):
        raise argparse.ArgumentTypeError("Expected an HTTPS origin without credentials, path, query or fragment") from None


def definitions(server, trust_project_ca):
    result = ["API_BASE_URL=" + origin(server)]
    if trust_project_ca:
        result.append("API_CA_ASSET=assets/local-ca.pem")
    return result + win.windows_push_definitions()


def sources():
    return {**win.sources(), Path(__file__).relative_to(win.ROOT).as_posix(): win.digest(Path(__file__))}


def assemble(target, output, server, trust_project_ca):
    flags = ",".join(b64encode(v.encode()).decode() for v in definitions(server, trust_project_ca))
    env = dict(os.environ, PUB_CACHE=str(win.ROOT/".tools/pub-cache"), CI="true",
               FLUTTER_SUPPRESS_ANALYTICS="true", DART_SUPPRESS_ANALYTICS="true")
    subprocess.run([win.SDK/"bin/flutter.bat", "assemble", "--no-version-check",
        "--output="+str(output), "-dTargetPlatform=windows-x64", "-dTrackWidgetCreation=false",
        "-dBuildMode=release", "-dTargetFile="+target, "--DartDefines="+flags,
        "release_bundle_windows-x64_assets"], cwd=win.CLIENT, env=env, check=True, timeout=600)


def base_package():
    release = json.loads(win.REPORT.read_text(encoding="utf-8"))
    if not re.fullmatch(r"Windows-x64(?:-[a-z0-9_]+)?", release["folder"]):
        raise RuntimeError("Unexpected base Windows package")
    folder = win.OUT/release["folder"]
    if (release["source_files"] != win.sources() or not release["first_frame_verified"]
            or win.inventory(folder) != release["artifacts"]):
        raise RuntimeError("Rebuild and check the current base Windows package first")
    return release, folder


def build(server, trust_project_ca=False, *, report=REPORT, verification_only=False):
    server = origin(server)
    release, base = base_package()
    checked = sources()
    base_hash = win.digest(win.REPORT)
    win.BUILD.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="server-release-",dir=win.BUILD))
    print("Building Windows AOT with explicit server and CA settings", flush=True)
    assemble("lib/main.dart", work/"bundle", server, trust_project_ca)
    if win.inventory(work/"bundle/flutter_assets") != win.inventory(base/"data/flutter_assets"):
        raise RuntimeError("Unexpected Flutter asset differences")
    destination = win.OUT/("Windows-server-x64-"+uuid.uuid4().hex[:12])
    shutil.copytree(base,destination)
    shutil.copy2(work/"bundle/windows/app.so",destination/"data/app.so")
    win.startup(destination)
    if checked != sources() or base_hash != win.digest(win.REPORT):
        raise RuntimeError("Client source or base package changed during build")
    record = dict(generated_at=datetime.now(timezone.utc).isoformat(), folder=destination.name,
        executable=win.EXE, origin=server, trust_source="system-and-project" if trust_project_ca else "system",
        project_ca_loaded=trust_project_ca, project_ca_asset_present=True,
        project_ca_sha256=win.digest(win.CA) if trust_project_ca else None,
        defines=definitions(server,trust_project_ca), source_files=checked,
        base_release_report_sha256=base_hash, artifacts=win.inventory(destination),
        release_aot=True, first_frame_verified=True, separate_server_build=True,
        verification_only=verification_only, remote_server_contact_verified=False,
        remote_login_or_wss_verified=False, complete_system=False)
    report.write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
    print("PASS Windows server client compiled and first frame verified", flush=True)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, type=origin)
    parser.add_argument("--trust-project-ca", action="store_true")
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    if args.plan:
        print(json.dumps(dict(origin=args.origin,defines=definitions(args.origin,args.trust_project_ca),
            project_ca_loaded=args.trust_project_ca),indent=2))
        return
    build(args.origin,args.trust_project_ca)


if __name__ == "__main__":
    main()
