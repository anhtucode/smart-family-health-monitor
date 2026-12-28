"""Build the pinned notification API probe using the project-local .NET SDK."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import shutil

from bootstrap_dotnet import ROOT, SDK, environment

PROJECT = ROOT / 'native/windows-notifications'
BUILD = ROOT / '.runtime/local-stack/windows-notifications'


def main():
    BUILD.mkdir(exist_ok=True)
    project = PROJECT / 'FamilyHealth.Notifications.csproj'
    command = [SDK / 'dotnet.exe', 'build', project, '-c', 'Release', '--nologo',
               '-o', BUILD / 'bin', '-p:BaseIntermediateOutputPath=' + str(BUILD / 'obj') + '/']
    if (PROJECT / 'packages.lock.json').is_file() and '--update-lock' not in sys.argv:
        command.append('-p:RestoreLockedMode=true')
    subprocess.run(command, cwd=PROJECT, env=environment(), check=True, timeout=600)
    print('Built Windows notification API probe', flush=True)
    executable = BUILD / 'bin/family_health_notifications.exe'
    result = subprocess.run([executable, '--probe'],
                            env=environment(), cwd=BUILD / 'bin', capture_output=True, text=True, timeout=45)
    if result.returncode:
        raise RuntimeError('Windows notification API probe failed ' + result.stdout[-1000:])
    probe = json.loads(result.stdout)
    calls = ['probe', 'token', 'suspend', 'unknown']
    payload = ''.join(json.dumps(dict(id=i+1, op=op))+'\n' for i,op in enumerate(calls))
    protocol = subprocess.run([executable, '--serve', '11111111-1111-4111-8111-111111111111'],
        input=payload, env=environment(), cwd=BUILD / 'bin', capture_output=True, text=True, timeout=45)
    responses = [json.loads(line) for line in protocol.stdout.splitlines()]
    if (protocol.returncode or responses != [
            dict(id=1,result=dict(supported=True)), dict(id=2,result=None),
            dict(id=3,result=True), dict(id=4,error='WINDOWS_PUSH_UNAVAILABLE')]):
        raise RuntimeError('Native helper protocol check failed')
    paths = [Path(__file__), ROOT / 'tools/bootstrap_dotnet.py', ROOT / 'tools/dotnet-sdk.json',
             *sorted(p for p in PROJECT.iterdir() if p.is_file())]
    sources = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), source_files=sources,
                  dll_sha256=hashlib.sha256((BUILD / 'bin/family_health_notifications.dll').read_bytes()).hexdigest(),
                  sdk_version=json.loads((ROOT / '.tools/dotnet-toolchain.json').read_text())['version'],
                  windows_app_sdk='1.8.260921001', probe=probe, flutter_integration_complete=False,
                  microsoft_entra_identity_configured=False, complete_system=False)
    report['protocol_without_registration_verified'] = True
    runtime = json.loads((BUILD/'bin/family_health_notifications.runtimeconfig.json').read_text())
    version = next(f['version'] for f in runtime['runtimeOptions']['includedFrameworks']
                   if f['name']=='Microsoft.NETCore.App')
    runtime_package = ROOT/'.tools/nuget/microsoft.netcore.app.runtime.win-x64'/version
    sdk_package = ROOT/'.tools/nuget/microsoft.windowsappsdk/1.8.260921001'
    for source, target in [
        (runtime_package/'LICENSE.TXT', 'dotnet-LICENSE.txt'),
        (runtime_package/'THIRD-PARTY-NOTICES.TXT', 'dotnet-NOTICES.txt'),
        (sdk_package/'license.txt', 'windows-app-sdk-LICENSE.txt'),
        (sdk_package/'NOTICE.txt', 'windows-app-sdk-NOTICE.txt'),
    ]:
        shutil.copy2(source, BUILD/'bin'/target)
    report['bundle_files'] = {p.relative_to(BUILD/'bin').as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                             for p in sorted((BUILD/'bin').rglob('*')) if p.is_file()}
    (ROOT / 'output/windows-notifications-preparation.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(probe))


if __name__ == '__main__':
    main()
