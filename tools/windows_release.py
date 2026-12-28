"""Build the local-only Windows Flutter release using installed MinGW-w64."""
from __future__ import annotations

from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid
from urllib.request import url2pathname
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "client"
WIN = CLIENT / "windows"
BUILD = CLIENT / "build"
OUT = ROOT / "output"
REPORT = OUT / "windows-release.json"
SDK = Path(json.loads((ROOT / ".tools/flutter-toolchain.json").read_text(encoding="utf-8-sig"))["sdk"])
CA = OUT / "local-ca.pem"
ORIGIN = "https://localhost:8443"
EXE = "family_health.exe"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def inventory(folder):
    return {p.relative_to(folder).as_posix():digest(p) for p in sorted(folder.rglob("*")) if p.is_file()}


def sources():
    files = [Path(__file__).resolve(), CLIENT / "pubspec.yaml", CLIENT / "pubspec.lock",
             WIN / "flutter/generated_plugin_registrant.cc", WIN / "flutter/generated_plugin_registrant.h"]
    for folder in [CLIENT / "assets", CLIENT / "lib", WIN / "runner"]:
        files.extend(p for p in folder.rglob("*") if p.is_file())
    helper = json.loads((OUT / "windows-notifications-preparation.json").read_text())
    files.extend(ROOT / p for p in helper["source_files"])
    config = ROOT / ".tools/windows-push.json"
    if config.exists():
        windows_push_definitions()
        files.append(config)
    return {p.relative_to(ROOT).as_posix():digest(p) for p in sorted(files)}


def notification_bundle():
    record = json.loads((OUT / "windows-notifications-preparation.json").read_text())
    folder = ROOT / ".runtime/local-stack/windows-notifications/bin"
    if (any(digest(ROOT / p) != sha for p, sha in record["source_files"].items())
            or inventory(folder) != record["bundle_files"]
            or record["probe"].get("activator_registered") is not False
            or record.get("protocol_without_registration_verified") is not True):
        raise RuntimeError("Rebuild the native notification helper before packaging")
    return folder


def windows_push_definitions():
    path = ROOT / ".tools/windows-push.json"
    if not path.exists():
        return []
    if path.is_symlink():
        raise RuntimeError("Use a project-local public Windows Push configuration")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or set(value) != {"remote_object_id"}:
        raise RuntimeError("Expected only the public service principal Object ID")
    try:
        remote = str(uuid.UUID(value["remote_object_id"]))
    except (ValueError, TypeError, AttributeError):
        raise RuntimeError("Invalid Windows Push Object ID") from None
    if remote == str(uuid.UUID(int=0)):
        raise RuntimeError("Windows Push requires a real service principal Object ID")
    return ["ENABLE_WINDOWS_PUSH=true", "WNS_REMOTE_ID=" + remote]


def assemble(target, output):
    definitions = ["API_CA_ASSET=assets/local-ca.pem", "API_BASE_URL=" + ORIGIN]
    definitions.extend(windows_push_definitions())
    flags = ",".join(b64encode(d.encode()).decode() for d in definitions)
    env = dict(os.environ, PUB_CACHE=str(ROOT / ".tools/pub-cache"), CI="true",
               FLUTTER_SUPPRESS_ANALYTICS="true", DART_SUPPRESS_ANALYTICS="true")
    subprocess.run([str(SDK / "bin/flutter.bat"), "assemble", "--no-version-check", "--output="+str(output),
                    "-dTargetPlatform=windows-x64", "-dTrackWidgetCreation=false", "-dBuildMode=release",
                    "-dTargetFile="+target, "--DartDefines="+flags, "release_bundle_windows-x64_assets"],
                   check=True, cwd=CLIENT, env=env, timeout=600)
    if digest(output / "flutter_assets/assets/local-ca.pem") != digest(CA):
        raise RuntimeError("Bundled CA does not match the local Backend")


def runner(work, ephemeral):
    wrapper = ephemeral / "cpp_client_wrapper"
    packages = json.loads((CLIENT / ".dart_tool/package_config.json").read_text(encoding="utf-8"))
    uri = urlsplit(next(p["rootUri"] for p in packages["packages"] if p["name"] == "file_selector_windows"))
    if uri.scheme != "file" or uri.netloc:
        raise ValueError("Expected local file_selector_windows source")
    picker = Path(url2pathname(uri.path)) / "windows"
    if not picker.resolve().is_relative_to((ROOT / ".tools/pub-cache").resolve()):
        raise ValueError("Use the locked project plugin cache")
    cpp = WIN / "runner"
    tool = shutil.which("g++.exe")
    if not tool or subprocess.check_output([tool, "-dumpmachine"], text=True).strip() != "x86_64-w64-mingw32":
        raise RuntimeError("MinGW-w64 for Windows x64 is required")
    windres = Path(tool).with_name("windres.exe")
    # MinGW defines a function for each COM smart pointer typedef. Keep the
    # header declaration and omit only its duplicate from the temporary copy.
    duplicate = "_COM_SMARTPTR_TYPEDEF(IFileDialog, IID_IFileDialog);"
    original = (picker / "file_selector_plugin.cpp").read_text(encoding="utf-8")
    if original.count(duplicate) != 1 or duplicate not in (picker / "file_dialog_controller.h").read_text(encoding="utf-8"):
        raise RuntimeError("Review the COM declarations in the new plugin version")
    fixed = work / "file_selector_plugin.cpp"
    fixed.write_text(original.replace(duplicate, ""), encoding="utf-8")
    units = [cpp / name for name in ("main.cpp","flutter_window.cpp","utils.cpp","win32_window.cpp")]
    units += [wrapper / (name+".cc") for name in ("core_implementations","standard_codec","plugin_registrar",
                                                  "flutter_engine","flutter_view_controller")]
    units += [picker / name for name in ("file_dialog_controller.cpp","file_selector_windows.cpp",
                                         "messages.g.cpp","string_utils.cpp")]
    units += [fixed, WIN / "flutter/generated_plugin_registrant.cc"]
    common = [tool, "-O1", "-std=c++17", "-DFLUTTER_PLUGIN_IMPL", "-DUNICODE", "-D_UNICODE",
              "-DNOMINMAX", "-D_WIN32_WINNT=0x0A00"]
    common.extend("-I"+str(path) for path in [wrapper / "include", ephemeral, picker / "include", picker, WIN])
    for header in ["windows.h","shellapi.h","limits","cstdint","string","variant"]:
        common.extend(["-include",header])

    def compile_unit(path):
        obj = work / (path.name+".o")
        subprocess.run([*common,"-c",path,"-o",obj],check=True,timeout=180)
        return obj

    with ThreadPoolExecutor(max_workers=2) as executor:
        objects = list(executor.map(compile_unit,units))
    rc = work / "app.rc"
    rc.write_text('#define FLUTTER_VERSION "0.1.0+1"\n#include "Runner.rc"\n1 24 "runner.exe.manifest"\n',encoding="ascii")
    resource = work / "app.res.o"
    subprocess.run([windres,"-I.","-DFLUTTER_VERSION_MAJOR=0","-DFLUTTER_VERSION_MINOR=1",
                    "-DFLUTTER_VERSION_PATCH=0","-DFLUTTER_VERSION_BUILD=1","-i",rc,"-O","coff","-o",resource],
                   cwd=cpp,check=True,timeout=60)
    subprocess.run([tool,"-o",work / EXE,"-mwindows","-municode","-static","-s",*objects,resource,
                    ephemeral / "flutter_windows.dll","-ldwmapi","-lshell32","-lole32","-loleaut32",
                    "-luuid","-lcomdlg32","-lshlwapi","-lgdi32","-luser32","-ladvapi32"],check=True,timeout=90)
    return subprocess.check_output([tool,"-dumpfullversion"],text=True).strip(), picker.parent


def startup(folder):
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    result = subprocess.run([folder / EXE,"--check-startup"],cwd=folder,stdin=subprocess.DEVNULL,
                            capture_output=True,timeout=60,startupinfo=info)
    if result.returncode or b"ERROR:" in result.stderr or b"Unhandled Exception" in result.stderr:
        raise RuntimeError("Windows first frame failed, exit "+str(result.returncode))


def main():
    files = sources()
    helper = notification_bundle()
    if digest(CLIENT / "assets/local-ca.pem") != digest(CA) or b"PRIVATE KEY" in CA.read_bytes():
        raise RuntimeError("Use only the project's current public Backend certificate")
    allowed = {".keep","local-ca.pem","fonts/Roboto-Regular.ttf","fonts/Roboto-Bold.ttf","fonts/LICENSE.txt"}
    if set(inventory(CLIENT / "assets")) - allowed:
        raise RuntimeError("Review extra assets before bundling")
    BUILD.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="win-release-",dir=BUILD))
    bundle = work / "bundle"
    ephemeral = WIN / "flutter/ephemeral"
    print("Building release AOT for lib/main.dart",flush=True)
    assemble("lib/main.dart",bundle)
    print("Compiling runner and native file_selector_windows",flush=True)
    version, plugin = runner(work,ephemeral)
    stage = work / "app"
    data = stage / "data"
    data.mkdir(parents=True)
    shutil.copy2(work / EXE,stage)
    shutil.copy2(ephemeral / "flutter_windows.dll",stage)
    shutil.copy2(ephemeral / "icudtl.dat",data)
    shutil.copy2(bundle / "windows/app.so",data)
    shutil.copytree(bundle / "flutter_assets",data / "flutter_assets")
    shutil.copy2(plugin / "LICENSE",stage / "file-selector-LICENSE.txt")
    shutil.copy2(SDK / "LICENSE",stage / "flutter-LICENSE.txt")
    shutil.copytree(helper, stage / "notifications")
    target = OUT / "Windows-x64"
    if target.exists():
        target = OUT / ("Windows-x64-"+work.name[len("win-release-"):])
    if target.exists() or target.is_symlink():
        raise RuntimeError("Output exists")
    shutil.copytree(stage,target)
    print("Checking first Flutter frame in packaged EXE",flush=True)
    startup(target)
    if sources() != files or inventory(stage) != inventory(target):
        raise RuntimeError("Source or release changed during build")
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(),folder=target.name,
                  executable=EXE,origin=ORIGIN,ca_sha256=digest(CA),source_files=files,
                  artifacts=inventory(target),mingw_version=version,plugin=plugin.name,
                  flutter_aot_release=True,first_frame_verified=True,native_file_picker_compiled=True,
                  native_file_picker_verified=False,native_wns_verified=False,complete_system=False)
    REPORT.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print("PASS Windows x64 Flutter release and first frame in "+target.name)


if __name__ == "__main__":
    main()
