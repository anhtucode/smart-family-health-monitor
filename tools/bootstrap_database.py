"""Project-local PostgreSQL/pgvector runtime. No shell initialization or Windows service."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import urllib.request
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
TOOLS=ROOT/'.tools'
RUNTIME=ROOT/'.runtime'
SPEC=json.loads((ROOT/'tools/database-runtime.json').read_text(encoding='utf-8'))

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def environment():
    env=dict(os.environ)
    env['MAMBA_ROOT_PREFIX']=str(TOOLS/'mamba')
    env['CONDA_PKGS_DIRS']=str(TOOLS/'mamba/pkgs')
    return env

def verify_installed(locked,prefix):
    for package in locked:
        name=package['name']+'-'+package['version']+'-'+package['build']
        metadata=prefix/'conda-meta'/(name+'.json')
        if not metadata.is_file():raise RuntimeError('Missing installed package record: '+name)
        installed=json.loads(metadata.read_text(encoding='utf-8'))
        if installed.get('sha256')!=package['sha256']:raise RuntimeError('Installed package SHA-256 differs from lock: '+name)
        cached=list((TOOLS/'mamba/pkgs').rglob(name+'.conda'))+list((TOOLS/'mamba/pkgs').rglob(name+'.tar.bz2'))
        if not cached or any(digest(p)!=package['sha256'] for p in cached):raise RuntimeError('Cached package bytes differ from SHA-256 lock: '+name)
    for name in ('postgres.exe','pg_ctl.exe','initdb.exe','psql.exe'):
        if not (prefix/'Library/bin'/name).is_file():raise RuntimeError('PostgreSQL executable missing: '+name)
    if not (prefix/'Library/lib/vector.dll').is_file():raise RuntimeError('pgvector DLL missing')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan-only',action='store_true')
    args=parser.parse_args()
    TOOLS.mkdir(exist_ok=True);RUNTIME.mkdir(exist_ok=True)
    folder=TOOLS/'micromamba';folder.mkdir(exist_ok=True)
    archive=folder/'micromamba-win-64.tar.bz2';executable=folder/'micromamba.exe'
    spec=SPEC['micromamba']
    if not archive.is_file():
        request=urllib.request.Request(spec['url'],headers={'User-Agent':'SmartFamilyHealth-Bootstrap/1'})
        with urllib.request.urlopen(request,timeout=60) as response, archive.with_suffix('.partial').open('wb') as target:
            while block:=response.read(1024*1024):target.write(block)
        archive.with_suffix('.partial').replace(archive)
    if digest(archive)!=spec['sha256']:raise RuntimeError('Micromamba archive SHA-256 mismatch')
    if not executable.is_file():
        with tarfile.open(archive,'r:bz2') as source:
            member=source.getmember('Library/bin/micromamba.exe')
            if not member.isfile():raise RuntimeError('Unexpected Micromamba executable member')
            data=source.extractfile(member).read()
            if hashlib.sha256(data).hexdigest()!=spec['executable_sha256']:raise RuntimeError('Micromamba executable SHA-256 mismatch')
            executable.write_bytes(data)
    if digest(executable)!=spec['executable_sha256']:raise RuntimeError('Micromamba executable was modified')
    prefix=TOOLS/'database'
    lock=ROOT/'tools/database-packages.win64.lock.json'
    if not args.plan_only and (prefix/'conda-meta/history').is_file():
        verify_installed(json.loads(lock.read_text(encoding='utf-8'))['packages'],prefix)
        print('Existing PostgreSQL/pgvector runtime verified; no package or running process changed.',flush=True)
        return
    command=[str(executable),'--no-rc','create','--prefix',str(TOOLS/'database'),'--override-channels','--channel',SPEC['channel'],'--strict-channel-priority','postgresql='+SPEC['postgresql'],'pgvector='+SPEC['pgvector'],'--dry-run','--json']
    result=subprocess.run(command,cwd=ROOT,env=environment(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    (RUNTIME/'database-plan-stderr.log').write_text(result.stderr,encoding='utf-8')
    if result.returncode:raise RuntimeError('Database environment planning failed; inspect .runtime/database-plan-stderr.log')
    plan=json.loads(result.stdout)
    (RUNTIME/'database-plan.json').write_text(json.dumps(plan,indent=2)+'\n',encoding='utf-8')
    links=plan.get('actions',{}).get('LINK',[])
    print('Planned project-local packages:',', '.join(p['name']+'='+p['version'] for p in links),flush=True)
    if args.plan_only:return
    locked=json.loads((ROOT/'tools/database-packages.win64.lock.json').read_text(encoding='utf-8'))['packages']
    planned={(p['name'],p['version'],p['build'],p['sha256']) for p in links}
    expected={(p['name'],p['version'],p['build'],p['sha256']) for p in locked}
    # Existing environments can yield an empty plan. The explicit lock is still
    # authoritative; never replace a nonempty prefix with unrelated contents.
    prefix=TOOLS/'database'
    if links and planned!=expected:raise RuntimeError('Resolved packages differ from the reviewed lock; inspect a new plan before updating it.')
    if prefix.exists() and any(prefix.iterdir()) and not (prefix/'conda-meta/history').is_file():raise RuntimeError('Database prefix has unrecognized contents; refusing to overwrite.')
    for package in locked:
        parsed=urlsplit(package['url'])
        if parsed.scheme!='https' or parsed.hostname!='conda.anaconda.org' or not parsed.path.startswith('/conda-forge/'):raise RuntimeError('Unexpected package channel in lock')
    explicit=RUNTIME/'database-explicit.txt'
    explicit.write_text('@EXPLICIT\n'+'\n'.join(p['url']+'#'+p['md5'] for p in locked)+'\n',encoding='utf-8')
    command=[str(executable),'--no-rc','create','--prefix',str(prefix),'--file',str(explicit),'--skip-run-link-scripts','--no-shortcuts','--yes','--json']
    with (RUNTIME/'database-install.log').open('wb') as log:
        result=subprocess.run(command,cwd=ROOT,env=environment(),stdout=log,stderr=subprocess.STDOUT)
    if result.returncode:raise RuntimeError('Database runtime installation failed; inspect .runtime/database-install.log')
    verify_installed(locked,prefix)
    print('PostgreSQL/pgvector runtime installed and package SHA-256 verified; no database cluster or Windows service created.',flush=True)

if __name__=='__main__':main()
