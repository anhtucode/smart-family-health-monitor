"""Explicit Android API and trust settings, independent of the Windows build tools."""
import argparse
import ipaddress
from pathlib import Path
import re
from urllib.parse import urlsplit

LOCAL_ORIGIN = "https://localhost:8443"


def origin(value):
    try:
        if not value.isascii() or re.search(r"[\s\\?#]",value):
            raise ValueError()
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.path not in ("","/")):
            raise ValueError()
        host = parsed.hostname
        try:
            ip = ipaddress.ip_address(host)
            host = "["+str(ip)+"]" if ip.version == 6 else str(ip)
        except ValueError:
            label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
            if len(host)>253 or not re.fullmatch(rf"{label}(?:\.{label})*",host):
                raise ValueError()
        port = parsed.port
        if port is not None and not 1 <= port <= 65535:
            raise ValueError()
        return "https://"+host+(":"+str(port) if port not in (None,443) else "")
    except (ValueError,AttributeError):
        raise argparse.ArgumentTypeError("Expected an HTTPS origin without credentials, path, query or fragment") from None


def profile(server=None, trust_project_ca=False, verification_only=False):
    if verification_only and server is None:
        raise ValueError("Verification builds require an explicit server origin")
    return dict(origin=origin(server) if server is not None else LOCAL_ORIGIN,
                mode="server" if server is not None else "local",
                project_ca_loaded=server is None or trust_project_ca,
                verification_only=bool(verification_only))


def definitions(settings):
    result = ["API_BASE_URL="+settings["origin"]]
    if settings["project_ca_loaded"]:
        result.append("API_CA_ASSET=assets/local-ca.pem")
    return result


def output_names(settings):
    if settings["verification_only"]:
        return "FamilyHealth-server-build-check.apk","android-server-build-check.json"
    if settings["mode"] == "server":
        return "FamilyHealth-server-debug.apk","android-server-apk-verification.json"
    return "FamilyHealth-debug.apk","android-apk-verification.json"


def build_command(root, folder, firebase_configured, settings):
    result = ["powershell.exe","-NoProfile","-File",str(root/"scripts/flutter.ps1"),
              "build","apk","--debug","--no-pub"]
    result += ["--dart-define="+value for value in definitions(settings)]
    if firebase_configured:
        result += ["--dart-define-from-file="+str(folder/"firebase-dart-defines.json")]
    return result


def local_properties(path, sdk, flutter, *, built=False):
    lines = [line for line in path.read_text(encoding="utf-8").splitlines()
             if line and not line.startswith("#")]
    values = dict(line.split("=",1) for line in lines)
    base = {"flutter.sdk","sdk.dir"}
    complete = base|{"flutter.buildMode","flutter.versionName","flutter.versionCode"}
    if len(values) != len(lines) or set(values) not in (base,complete) or (built and set(values) != complete):
        raise ValueError("Unexpected Android build properties")
    def resolved(name):
        return Path(values[name].replace("\\\\","\\").replace("\\:",":")).resolve()
    if resolved("sdk.dir") != Path(sdk).resolve() or resolved("flutter.sdk") != Path(flutter).resolve():
        raise ValueError("Android build toolchain paths changed")
    if "flutter.buildMode" in values and values["flutter.buildMode"] != "debug":
        raise ValueError("Expected debug Android build properties")
    return values
