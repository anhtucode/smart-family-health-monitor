"""Extract a pinned official Mosquitto package locally; never run its installer or VC redist."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request
import uuid
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[1]
TOOLS=ROOT/'.tools'
SPEC=json.loads((ROOT/'tools/mosquitto-runtime.json').read_text(encoding='utf-8'))
DEST=TOOLS/'mosquitto'

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def download(spec):
    folder=TOOLS/'mosquitto-downloads';folder.mkdir(exist_ok=True)
    path=folder/spec['url'].rsplit('/',1)[1]
    if not path.is_file():
        partial=path.with_suffix('.download')
        print('Downloading '+path.name,flush=True)
        request=urllib.request.Request(spec['url'],headers={'User-Agent':'SmartFamilyHealth-Bootstrap/1'})
        with urllib.request.urlopen(request,timeout=45) as source,partial.open('wb') as target:
            while block:=source.read(32768):target.write(block)
        if partial.stat().st_size!=spec['size'] or digest(partial)!=spec['sha256']:raise RuntimeError('Downloaded package size/SHA-256 mismatch')
        partial.replace(path)
    if path.stat().st_size!=spec['size'] or digest(path)!=spec['sha256']:raise RuntimeError('Cached package size/SHA-256 mismatch')
    return path

def command(arguments):
    env=dict(os.environ)
    env['PATH']=str(TOOLS/'database/Library/bin')+os.pathsep+env.get('PATH','')
    result=subprocess.run(list(map(str,arguments)),cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW,timeout=90)
    if result.returncode:
        (ROOT/'.runtime/mosquitto-bootstrap.log').write_bytes(result.stdout)
        raise RuntimeError('Extraction failed; inspect .runtime/mosquitto-bootstrap.log')
    return result.stdout

def main():
    archive=download(SPEC['archive']);package=download(SPEC['archiver'])
    archiver=TOOLS/'archive-tools';manifest=archiver/'info/paths.json'
    if not manifest.is_file():
        dbspec=json.loads((ROOT/'tools/database-runtime.json').read_text(encoding='utf-8'))
        mamba=TOOLS/'micromamba/micromamba.exe'
        if not mamba.is_file() or digest(mamba)!=dbspec['micromamba']['executable_sha256']:raise RuntimeError('Prepare the checksum-verified database bootstrap first')
        command([mamba,'--no-rc','package','extract',package,archiver])
    for item in json.loads(manifest.read_text(encoding='utf-8'))['paths']:
        path=archiver/item['_path']
        if not path.resolve().is_relative_to(archiver.resolve()):raise RuntimeError('Unexpected archiver member path')
        if item.get('sha256') and (not path.is_file() or digest(path)!=item['sha256']):raise RuntimeError('Archiver file differs from its locked package manifest')
    installed=DEST/'verified-files.json'
    if installed.is_file():
        data=json.loads(installed.read_text(encoding='utf-8'))
        if data.get('archive_sha256')!=SPEC['archive']['sha256'] or set(data.get('files',{}))!=set(SPEC['files']):raise RuntimeError('Installed broker manifest does not match the pinned package')
        for name,expected in data['files'].items():
            if Path(name).name!=name or not (DEST/name).is_file() or digest(DEST/name)!=expected:raise RuntimeError('Installed broker file changed')
    else:
        if DEST.exists():raise RuntimeError('An unrecognized broker directory exists; it was not overwritten')
        stage=TOOLS/('mosquitto-extract-'+uuid.uuid4().hex)
        if stage.resolve().parent!=TOOLS.resolve() or DEST.resolve().parent!=TOOLS.resolve():raise RuntimeError('Extraction paths must stay within project .tools')
        if any(Path(name).name!=name for name in SPEC['files']):raise RuntimeError('Extraction allowlist must contain only filenames')
        command([archiver/'bin/7z.exe','e','-y','-o'+str(stage),archive,*SPEC['files']])
        actual={p.name for p in stage.iterdir()}
        if actual!=set(SPEC['files']) or any(not p.is_file() for p in stage.iterdir()):raise RuntimeError('Unexpected broker extraction contents')
        files={name:digest(stage/name) for name in SPEC['files']}
        (stage/'verified-files.json').write_text(json.dumps({'archive_sha256':SPEC['archive']['sha256'],'files':files},indent=2)+'\n',encoding='utf-8')
        stage.rename(DEST)
    help_text=command([DEST/'mosquitto.exe','-h']).decode('utf-8',errors='replace')
    if ('mosquitto version '+SPEC['version']) not in help_text:raise RuntimeError('Unexpected extracted broker version')
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'version':SPEC['version'],'archive_sha256':SPEC['archive']['sha256'],'source':SPEC['archive']['url'],'package_authenticity':'official HTTPS download; measured digest pin; unsigned installer was not executed','files_verified':len(SPEC['files']),'installer_executed':False,'vc_redist_executed':False,'windows_service_registered':False,'broker_running_verified':False,'complete_system':False}
    (ROOT/'output/mosquitto-install-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print('Mosquitto '+SPEC['version']+' extracted/verified in .tools; installer, redist and service installation were not executed.')

if __name__=='__main__':
    try:main()
    except Exception as error:
        print(str(error) if isinstance(error,RuntimeError) else 'Mosquitto bootstrap failed; cached packages retained for inspection.',file=sys.stderr);raise SystemExit(1)
