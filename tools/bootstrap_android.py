"""Prepare only by default. SDK download/install requires an explicit license acceptance flag."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import urllib.request
import uuid
import zipfile
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
TOOLS=ROOT/'.tools'
SDK=TOOLS/'android-sdk'
PLAN_PATH=ROOT/'tools/android-sdk-plan.json'

def sha256(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def verify_plan(plan):
    if plan['sdk_directory']!='.tools/android-sdk':raise RuntimeError('SDK install path must stay inside the project')
    license_path=ROOT/plan['license_copy']
    if license_path.resolve()!=(ROOT/'output/android-sdk-license.txt').resolve() or hashlib.sha256(license_path.read_text(encoding='utf-8').encode()).hexdigest()!=plan['license_text_sha256']:raise RuntimeError('SDK license differs from the prepared plan')
    if {p['license'] for p in plan['packages']}!={'android-sdk-license'}:raise RuntimeError('Plan includes a different license; review it explicitly')
    for package in plan['packages']:
        if not package['url'].startswith('https://dl.google.com/android/repository/') or not re.fullmatch(r'[a-f0-9]{40}',package['publisher_sha1']):raise RuntimeError('Unexpected package origin/checksum')
    return plan

def check_current_license(plan):
    request=urllib.request.Request(plan['metadata_url'],headers={'User-Agent':'SmartFamilyHealth-Bootstrap/1'})
    data=urllib.request.urlopen(request,timeout=30).read(8000001)
    if len(data)>8000000:raise RuntimeError('Unexpected repository metadata size')
    repository=ET.fromstring(data)
    license_text=next(item.text for item in repository.findall('license') if item.get('id')=='android-sdk-license')
    if hashlib.sha256(license_text.encode()).hexdigest()!=plan['license_text_sha256']:raise RuntimeError('Google license text changed after the plan; review the new terms first')

def command_tools(package):
    cache=TOOLS/'android-downloads';cache.mkdir(exist_ok=True)
    archive=cache/package['url'].rsplit('/',1)[1]
    if not archive.is_file():
        partial=archive.with_suffix('.part')
        print('Downloading pinned Google command-line tools',flush=True)
        with urllib.request.urlopen(package['url'],timeout=45) as response,partial.open('wb') as target:
            while block:=response.read(32768):target.write(block)
        if partial.stat().st_size!=package['size'] or hashlib.sha1(partial.read_bytes()).hexdigest()!=package['publisher_sha1']:raise RuntimeError('SDK tool archive size/checksum mismatch')
        partial.replace(archive)
    if archive.stat().st_size!=package['size'] or hashlib.sha1(archive.read_bytes()).hexdigest()!=package['publisher_sha1']:raise RuntimeError('Cached SDK tool archive does not match Google metadata')
    destination=SDK/'cmdline-tools/24.0'
    if destination.exists():
        manifest=destination/'verified-files.json'
        if not manifest.is_file():raise RuntimeError('Unrecognized command-line tools directory; it was not overwritten')
        installed=json.loads(manifest.read_text(encoding='utf-8'))
        if installed['archive_sha256']!=sha256(archive):raise RuntimeError('Command-line tools came from a different archive')
        for name,expected in installed['files'].items():
            path=destination/name
            if not path.resolve().is_relative_to(destination.resolve()) or not path.is_file() or sha256(path)!=expected:raise RuntimeError('Installed command-line tool file changed')
        return destination
    destination.parent.mkdir(parents=True,exist_ok=True)
    # The longest Google package member is near MAX_PATH under this workspace.
    # Keep staging short so extraction also works before the shorter final rename.
    stage=destination.parent/('s-'+uuid.uuid4().hex[:12])
    if not stage.resolve().is_relative_to(SDK.resolve()) or not destination.resolve().is_relative_to(SDK.resolve()):raise RuntimeError('SDK staging must stay inside project SDK directory')
    stage.mkdir()
    with zipfile.ZipFile(archive) as source:
        for member in source.infolist():
            path=PurePosixPath(member.filename)
            if not path.parts or path.parts[0]!='cmdline-tools' or any(part in ('..','.') or ':' in part for part in path.parts) or stat.S_ISLNK(member.external_attr>>16):raise RuntimeError('Unexpected command-line tool archive member')
            if len(path.parts)==1:continue
            target=stage.joinpath(*path.parts[1:])
            if member.is_dir():target.mkdir(parents=True,exist_ok=True)
            else:
                target.parent.mkdir(parents=True,exist_ok=True)
                with source.open(member) as content,target.open('wb') as output:
                    while block:=content.read(1024*1024):output.write(block)
    files={p.relative_to(stage).as_posix():sha256(p) for p in stage.rglob('*') if p.is_file()}
    if 'bin/sdkmanager.bat' not in files:raise RuntimeError('Archive lacks sdkmanager')
    (stage/'verified-files.json').write_text(json.dumps({'archive_sha256':sha256(archive),'publisher_sha1':package['publisher_sha1'],'files':files},indent=2)+'\n',encoding='utf-8')
    stage.rename(destination)
    return destination

def revisions(plan):
    result={}
    for package in plan['packages']:
        folder=SDK.joinpath(*package['path'].split(';'))
        properties=folder/'source.properties'
        if not properties.is_file():raise RuntimeError('Missing installed SDK package: '+package['path'])
        match=re.search(r'^Pkg\.Revision\s*=\s*(\S+)',properties.read_text(encoding='utf-8'),re.M)
        if not match or match.group(1)!=package['revision']:raise RuntimeError('Installed SDK revision differs from plan: '+package['path'])
        result[package['path']]=match.group(1)
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install',action='store_true')
    parser.add_argument('--accept-sdk-license',action='store_true',help='Explicit operator consent to the exact SDK license saved with this plan')
    args=parser.parse_args();plan=verify_plan(json.loads(PLAN_PATH.read_text(encoding='utf-8')))
    if not args.install:
        print('Plan only: '+str(len(plan['packages']))+' packages; '+str(round(plan['total_archive_bytes']/1024**2))+' MiB; '+plan['sdk_directory'])
        print('License: '+plan['license_url']+'; saved copy '+plan['license_copy'])
        print('No SDK download, installation or license acceptance performed.');return
    if not args.accept_sdk_license:raise RuntimeError('SDK installation requires explicit acceptance of the prepared Google SDK license; no SDK was downloaded')
    check_current_license(plan)
    command_tools(next(p for p in plan['packages'] if p['path']=='cmdline-tools;24.0'))
    (TOOLS/'android-user').mkdir(exist_ok=True)
    (TOOLS/'android-user/repositories.cfg').touch(exist_ok=True)
    (ROOT/'.runtime/android-sdk-consent.json').write_text(json.dumps({'accepted_at':datetime.now(timezone.utc).isoformat(),'source':'operator explicitly supplied --accept-sdk-license','license_text_sha256':plan['license_text_sha256'],'plan_sha256':sha256(PLAN_PATH)},indent=2)+'\n',encoding='utf-8')
    # SDK 24 delegates to Android CLI, which uses slash-separated package IDs.
    # Convert before invoking PowerShell so ';' cannot split a package argument.
    wanted=[p['path'].replace(';','/') for p in plan['packages'] if p['path']!='cmdline-tools;24.0']
    with (ROOT/'.runtime/android-sdk-install.log').open('wb') as log:
        result=subprocess.run(['powershell.exe','-NoProfile','-File',str(ROOT/'scripts/android-sdkmanager.ps1'),'--install','--channel=0',*wanted],cwd=ROOT,input=b'y\n'*20,stdout=log,stderr=subprocess.STDOUT,timeout=2400,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:raise RuntimeError('SDK manager failed; inspect .runtime/android-sdk-install.log')
    installed=revisions(plan)
    license_file=SDK/'licenses/android-sdk-license'
    if not license_file.is_file() or not re.search(r'[a-f0-9]{40}',license_file.read_text()):raise RuntimeError('SDK manager did not record license acceptance')
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'sdk_path':str(SDK),'packages':installed,'publisher_checksums':'Google metadata SHA-1 for command tools; official Android CLI verifies its package downloads','license_text_sha256':plan['license_text_sha256'],'sdkmanager_license_acceptance_recorded':True,'android_studio_installed':False,'machine_environment_changed':False,'apk_built':False,'native_ui_tested':False,'complete_system':False}
    (ROOT/'.tools/android-toolchain.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    (ROOT/'output/android-toolchain-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print('Pinned Android SDK packages verified inside project; APK/native UI remains to be built/tested.')

if __name__=='__main__':
    try:main()
    except Exception as error:
        print(str(error) if isinstance(error,RuntimeError) else
              'Android bootstrap failed ('+type(error).__name__+'): '+str(error),file=sys.stderr)
        raise SystemExit(1)
