"""Download the official standalone Ollama archive with SHA-256, never run its installer."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
SPEC=json.loads((ROOT/'tools/ollama-runtime.json').read_text(encoding='utf-8'))

def sha256(path):
    h=hashlib.sha256()
    with path.open('rb') as source:
        while block:=source.read(4*1024*1024):h.update(block)
    return h.hexdigest()

def main():
    folder=ROOT/'.tools/ollama';folder.mkdir(exist_ok=True)
    archive=ROOT/'.tools'/('ollama-'+SPEC['version']+'-windows-amd64.zip')
    partial=archive.with_suffix('.partial')
    if not archive.is_file():
        offset=partial.stat().st_size if partial.is_file() else 0
        headers={'User-Agent':'SmartFamilyHealth-Bootstrap/1'}
        if offset:headers['Range']='bytes='+str(offset)+'-'
        request=urllib.request.Request(SPEC['url'],headers=headers)
        with urllib.request.urlopen(request,timeout=60) as response:
            if offset and response.status==206:
                if not response.headers.get('Content-Range','').startswith('bytes '+str(offset)+'-'):raise RuntimeError('Unexpected resume range')
            else:offset=0
            total=offset;step=total//(100*1024*1024)
            with partial.open('ab' if offset else 'wb') as target:
                while block:=response.read(1024*1024):
                    target.write(block);total+=len(block)
                    if total>SPEC['size']:raise RuntimeError('Ollama archive exceeds pinned size')
                    if total//(100*1024*1024)>step:
                        step=total//(100*1024*1024);print('Ollama archive downloaded: '+str(total//(1024*1024))+' MiB',flush=True)
        if partial.stat().st_size!=SPEC['size']:raise RuntimeError('Incomplete Ollama archive; rerun to resume')
        if sha256(partial)!=SPEC['sha256']:raise RuntimeError('Ollama archive SHA-256 mismatch')
        partial.replace(archive)
    if sha256(archive)!=SPEC['sha256']:raise RuntimeError('Cached Ollama archive SHA-256 mismatch')
    with zipfile.ZipFile(archive) as source:
        members=source.infolist()
        (ROOT/'.runtime/ollama-archive-members.json').write_text(json.dumps([{'name':m.filename,'size':m.file_size} for m in members],indent=2)+'\n',encoding='utf-8')
        # The whole published archive is verified. Extract the CPU runtime only;
        # this machine has Intel integrated graphics and no supported CUDA GPU.
        for member in members:
            path=Path(member.filename)
            if path.is_absolute() or not (folder/path).resolve().is_relative_to(folder.resolve()):raise RuntimeError('Unsafe Ollama archive member')
            if any(part.lower().startswith(('cuda','rocm','vulkan','mlx')) for part in path.parts):continue
            if member.is_dir():(folder/path).mkdir(parents=True,exist_ok=True)
            else:
                target=folder/path;target.parent.mkdir(parents=True,exist_ok=True)
                with source.open(member) as src,target.open('wb') as dst:
                    while block:=src.read(1024*1024):dst.write(block)
    if not (folder/'ollama.exe').is_file():raise RuntimeError('Official archive lacks Ollama executable')
    print('Official Ollama archive verified and CPU runtime extracted. No installer, service or model has run.',flush=True)

if __name__=='__main__':main()
