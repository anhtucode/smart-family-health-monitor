"""Install a verified portable SDK in .tools, without machine-wide changes."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PIN = json.loads((ROOT / 'tools/dotnet-sdk.json').read_text())
TOOLS = ROOT / '.tools'
SDK = TOOLS / ('dotnet-' + PIN['version'])


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha512').hexdigest()


def environment():
    return dict(os.environ, DOTNET_ROOT=str(SDK), DOTNET_CLI_HOME=str(TOOLS / 'dotnet-user'),
                DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_NOLOGO='1', DOTNET_MULTILEVEL_LOOKUP='0',
                DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1', DOTNET_ADD_GLOBAL_TOOLS_TO_PATH='false',
                DOTNET_GENERATE_ASPNET_CERTIFICATE='false',
                NUGET_HTTP_CACHE_PATH=str(TOOLS / 'nuget-http'),
                NUGET_PLUGINS_CACHE_PATH=str(TOOLS / 'nuget-plugins'),
                NUGET_PACKAGES=str(TOOLS / 'nuget'))


def main():
    TOOLS.mkdir(exist_ok=True)
    with urllib.request.urlopen(PIN['manifest_url'], timeout=60) as response:
        manifest = json.load(response)
    matches = [f for r in manifest['releases'] for s in r.get('sdks', [])
               if s['version'] == PIN['version'] for f in s['files']
               if f['url'] == PIN['url'] and f['hash'] == PIN['sha512'] and f['rid'] == 'win-x64']
    if len(matches) != 1:
        raise RuntimeError('Pinned SDK does not match official Microsoft metadata')
    archive = TOOLS / ('dotnet-sdk-' + PIN['version'] + '-win-x64.zip')
    if not archive.is_file():
        if shutil.disk_usage(TOOLS).free < 3 * 1024**3:
            raise RuntimeError('Need 3 GiB free for SDK download and extraction')
        partial = archive.with_suffix('.part')
        print('Downloading portable .NET SDK ' + PIN['version'], flush=True)
        with urllib.request.urlopen(PIN['url'], timeout=120) as response, partial.open('wb') as out:
            shutil.copyfileobj(response, out, 4 * 1024**2)
        if digest(partial) != PIN['sha512']:
            raise RuntimeError('Downloaded SDK checksum mismatch')
        partial.replace(archive)
    if digest(archive) != PIN['sha512']:
        raise RuntimeError('SDK archive checksum mismatch')
    with zipfile.ZipFile(archive) as zipped:
        if not SDK.exists():
            staging = Path(tempfile.mkdtemp(dir=TOOLS, prefix='dotnet-unpack-'))
            for info in zipped.infolist():
                destination = (staging / info.filename).resolve()
                if not destination.is_relative_to(staging.resolve()):
                    raise RuntimeError('Unexpected SDK archive path')
            zipped.extractall(staging)
            staging.rename(SDK)
        # Check cached payloads as well, rather than trusting an old marker.
        for info in zipped.infolist():
            if info.is_dir():
                continue
            path = (SDK / info.filename).resolve()
            if not path.is_relative_to(SDK.resolve()) or not path.is_file():
                raise RuntimeError('Missing SDK payload')
            expected = hashlib.sha256(zipped.read(info)).digest()
            if hashlib.sha256(path.read_bytes()).digest() != expected:
                raise RuntimeError('SDK payload differs from verified archive')
    actual = subprocess.check_output([SDK / 'dotnet.exe', '--version'], cwd=SDK,
                                    env=environment(), text=True, timeout=45).strip()
    if actual != PIN['version']:
        raise RuntimeError('Installed SDK version mismatch')
    record = dict(version=actual, sdk=str(SDK), archive_sha512=PIN['sha512'],
                  isolated_cli_home=True, global_path_modified=False)
    (TOOLS / 'dotnet-toolchain.json').write_text(json.dumps(record, indent=2)+'\n')
    print('Verified portable SDK ' + actual, flush=True)


if __name__ == '__main__':
    main()
