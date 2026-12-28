"""Manage the project's CPU-only, loopback Ollama runtime and public model downloads."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from local_backend import identity, stop_owned, descendants

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.runtime/local-stack'
EXE=ROOT/'.tools/ollama/ollama.exe'
MODELS=ROOT/'.tools/ollama-models'
PID=PRIVATE/'ollama-process.json'
MODEL_NAMES=('qwen3:1.7b','embeddinggemma:300m')

def api(path,body=None,timeout=10):
    connection=http.client.HTTPConnection('127.0.0.1',11434,timeout=timeout)
    try:
        data=None if body is None else json.dumps(body).encode()
        connection.request('GET' if body is None else 'POST',path,body=data,headers={} if data is None else {'Content-Type':'application/json'})
        response=connection.getresponse();result=response.read(4*1024*1024+1)
        if response.status!=200 or len(result)>4*1024*1024:raise RuntimeError('Local Ollama request failed; inspect private Ollama log')
        return json.loads(result) if result else {}
    finally:connection.close()

def owned():
    if not PID.is_file():return None
    record=json.loads(PID.read_text(encoding='utf-8'))
    return record if record['executable']==str(EXE.resolve()) and identity(record['pid'])==record else None

def environment():
    # Do not forward Backend bearer/service/database/provider credentials.
    keys=('SystemRoot','WINDIR','PATH','TEMP','TMP','LOCALAPPDATA','APPDATA','USERPROFILE','USERDOMAIN','USERNAME','COMSPEC','PATHEXT','PROCESSOR_ARCHITECTURE','NUMBER_OF_PROCESSORS')
    env={key:value for key,value in os.environ.items() if key.upper() in {k.upper() for k in keys}}
    env.update(OLLAMA_HOST='127.0.0.1:11434',OLLAMA_MODELS=str(MODELS),OLLAMA_NO_CLOUD='true',OLLAMA_KEEP_ALIVE='30s',OLLAMA_MAX_LOADED_MODELS='1',OLLAMA_NUM_PARALLEL='1',OLLAMA_CONTEXT_LENGTH='8192',OLLAMA_VULKAN='false',OLLAMA_DEBUG='false')
    return env

def start():
    if owned():return
    if not EXE.is_file():raise RuntimeError('Run tools/bootstrap_ollama.py first')
    MODELS.mkdir(exist_ok=True)
    with (PRIVATE/'ollama.log').open('ab') as log:
        child=subprocess.Popen([str(EXE),'serve'],cwd=ROOT,env=environment(),stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    record=identity(child.pid)
    if not record:raise RuntimeError('Ollama exited during startup')
    PID.write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    deadline=time.monotonic()+30
    while time.monotonic()<deadline:
        if child.poll() is not None:raise RuntimeError('Ollama exited; inspect private log (port may already be in use)')
        try:
            if api('/api/version').get('version')=='0.40.21':return
        except (OSError,ValueError,RuntimeError):pass
        time.sleep(.5)
    raise RuntimeError('Ollama readiness deadline exceeded; process retained for inspection')

def hash_file(path):
    value=hashlib.sha256()
    with path.open('rb') as source:
        while block:=source.read(4*1024*1024):value.update(block)
    return value.hexdigest()

def pull(name):
    connection=http.client.HTTPConnection('127.0.0.1',11434,timeout=90)
    try:
        connection.request('POST','/api/pull',body=json.dumps({'model':name,'stream':True}),headers={'Content-Type':'application/json'})
        response=connection.getresponse()
        if response.status!=200:raise RuntimeError('Model download could not start')
        last=-1;complete=False;deadline=time.monotonic()+1800
        while time.monotonic()<deadline:
            line=response.readline(65537)
            if not line:break
            if len(line)>65536:raise RuntimeError('Unexpected download progress message')
            value=json.loads(line)
            if value.get('error'):raise RuntimeError('Public model download failed; inspect private Ollama log')
            if value.get('status')=='success':complete=True
            if value.get('total'):
                percent=int(value.get('completed',0)*100/value['total'])//10*10
                if percent>last:print(name+' download '+str(percent)+'%',flush=True);last=percent
        if not complete:raise RuntimeError('Model download incomplete; rerun pull-models to resume')
    finally:connection.close()

def verify_model(name,entry):
    family,tag=name.split(':',1)
    digest=entry.get('digest','').removeprefix('sha256:')
    if not re.fullmatch(r'[a-f0-9]{64}',digest):raise RuntimeError('Unexpected model manifest digest')
    # Ollama 0.40 keeps the canonical manifest as a content-addressed blob;
    # the legacy named file may be a compatibility wrapper with an extra layer.
    manifest=MODELS/'blobs'/('sha256-'+digest)
    if not manifest.is_file():manifest=MODELS/'manifests/registry.ollama.ai/library'/family/tag
    if not manifest.is_file() or hash_file(manifest)!=digest:raise RuntimeError('Model manifest bytes differ from Ollama tag digest')
    metadata=json.loads(manifest.read_text(encoding='utf-8'))
    blobs=[]
    for layer in [metadata['config'],*metadata['layers']]:
        expected=layer['digest']
        if not re.fullmatch(r'sha256:[a-f0-9]{64}',expected):raise RuntimeError('Unexpected model layer digest')
        path=MODELS/'blobs'/expected.replace(':','-')
        if not path.is_file() or path.stat().st_size!=layer['size'] or hash_file(path)!=expected[7:]:raise RuntimeError('Model layer SHA-256 or size mismatch')
        blobs.append({'digest':expected,'size':layer['size']})
    return {'source_model':name,'manifest_sha256':digest,'layers':blobs}

def pull_models():
    if not owned():raise RuntimeError('Start this project Ollama instance first')
    for name in MODEL_NAMES:pull(name)
    tags={entry['name']:entry for entry in api('/api/tags').get('models',[])}
    verified=[verify_model(name,tags[name]) for name in MODEL_NAMES]
    # Immutable aliases are snapshots; later pulls of upstream tags do not
    # silently change the model used to index/query this application's corpus.
    for model in verified:
        kind='chat' if model['source_model'].startswith('qwen3:') else 'embedding'
        alias='family-health-'+kind+':'+model['manifest_sha256'][:16]
        api('/api/copy',{'source':model['source_model'],'destination':alias})
        model['local_alias']=alias
    (PRIVATE/'models.json').write_text(json.dumps({'models':verified},indent=2)+'\n',encoding='utf-8')
    (ROOT/'output/local-models-verification.json').write_text(json.dumps({'generated_at':datetime.now(timezone.utc).isoformat(),'models':verified,'all_manifest_and_layer_sha256_verified':True,'actual_inference_verified':False,'complete_system':False},indent=2)+'\n',encoding='utf-8')
    print('Public model manifests and all blob SHA-256 verified; inference quality is not yet verified.',flush=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['start','status','pull-models','stop']);args=parser.parse_args()
    if not PRIVATE.is_dir():raise RuntimeError('Use scripts/ollama.ps1 to verify private log directory permissions')
    if args.action=='start':start()
    if args.action=='pull-models':pull_models()
    record=owned()
    if args.action=='stop' and record:
        models=api('/api/ps').get('models',[])
        for model in models:api('/api/generate',{'model':model['name'],'stream':False,'keep_alive':0},timeout=30)
        if api('/api/ps').get('models'):raise RuntimeError('Model runner remains loaded; refusing abrupt shutdown')
        children=descendants(record)
        console=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/conhost.exe'
        for child in children:
            path=Path(child['executable'])
            # Windows owns console hosts. Leave them to exit with their parents;
            # never terminate a system executable from this project controller.
            if path==console:continue
            if not path.is_relative_to(EXE.parent.resolve()):raise RuntimeError('Unexpected child executable; refusing automatic Ollama shutdown')
        for child in children:
            if Path(child['executable'])==console:continue
            if identity(child['pid'])==child:stop_owned(child)
        stop_owned(record);record=owned()
    result={'running':bool(record),'url':'http://127.0.0.1:11434','cloud_enabled':False,'windows_service_registered':False}
    if record:result['version']=api('/api/version').get('version')
    print(json.dumps(result,indent=2))

if __name__=='__main__':
    try:main()
    except Exception as error:
        print(str(error) if isinstance(error,RuntimeError) else 'Local Ollama operation failed; inspect private runtime logs.',file=sys.stderr);raise SystemExit(1)
