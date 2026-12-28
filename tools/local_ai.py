"""Run the real FastAPI service against pinned local Ollama aliases and the HTTPS Backend."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from local_backend import PRIVATE, ROOT, CA, identity, descendants, stop_owned, settings
import local_ollama

PID=PRIVATE/'ai-process.json'
ARTIFACT=PRIVATE/'ai-artifact.json'
PYTHON=ROOT/'.tools/ai-venv/Scripts/python.exe'

def source_fingerprint():
    files=sorted((ROOT/'ai/assistant').rglob('*.py'))+[ROOT/'ai/requirements.txt']
    return hashlib.sha256('\n'.join(p.relative_to(ROOT).as_posix()+':'+hashlib.sha256(p.read_bytes()).hexdigest() for p in files).encode()).hexdigest()

def public_model_config(config):
    return {key:config.get(key) for key in ('chat_model','chat_thinking','intent_thinking','chat_context_tokens','embedding_model','embedding_model_id','embedding_dimensions')}

def matches_running_source():
    record=current()
    if not record or not ARTIFACT.is_file() or not CA.is_file():return False
    artifact=json.loads(ARTIFACT.read_text(encoding='utf-8'))
    return artifact.get('process')==record and artifact.get('source_fingerprint')==source_fingerprint() and artifact.get('model_configuration')==public_model_config(settings()) and artifact.get('ca_sha256')==hashlib.sha256(CA.read_bytes()).hexdigest()

def current():
    if not PID.is_file():return None
    record=json.loads(PID.read_text(encoding='utf-8'))
    known=[record['root'],*record.get('children',[])]
    return record if any(identity(p['pid'])==p for p in known) else None

def health():
    connection=http.client.HTTPConnection('127.0.0.1',8090,timeout=3)
    try:
        connection.request('GET','/health');response=connection.getresponse();body=response.read(8193)
        return response.status==200 and len(body)<=8192
    except OSError:return False
    finally:connection.close()

def model_config():
    if not local_ollama.owned():raise RuntimeError('Start this project Ollama instance first')
    path=PRIVATE/'models.json'
    if not path.is_file():raise RuntimeError('Pull and verify local models first')
    models=json.loads(path.read_text(encoding='utf-8'))['models']
    tags={entry['name']:entry for entry in local_ollama.api('/api/tags').get('models',[])}
    for model in models:
        alias=model['local_alias']
        if tags.get(alias,{}).get('digest','').removeprefix('sha256:')!=model['manifest_sha256']:raise RuntimeError('Pinned model alias changed; refusing to start AI against mismatched embeddings')
    chat=next(m for m in models if m['source_model']=='qwen3:1.7b')
    embedding=next(m for m in models if m['source_model']=='embeddinggemma:300m')
    info=local_ollama.api('/api/show',{'model':embedding['local_alias']})
    dimensions=[v for k,v in info.get('model_info',{}).items() if k.endswith('.embedding_length')]
    if dimensions!=[768]:raise RuntimeError('Actual embedding model does not have expected 768 dimensions')
    config=settings()
    config.update(chat_model=chat['local_alias'],chat_thinking=False,intent_thinking=True,chat_context_tokens=8192,embedding_model=embedding['local_alias'],embedding_model_id='ollama:'+embedding['source_model']+'@sha256:'+embedding['manifest_sha256'],embedding_dimensions=768)
    return config

def start():
    if current():
        if not matches_running_source():raise RuntimeError('Running AI code/configuration is older than disk or not bound to this controller; stop then start to load it')
        return
    config=model_config()
    if not CA.is_file() or not PYTHON.is_file():raise RuntimeError('Prepare Backend TLS and the AI Python environment first')
    env=dict(os.environ,AI_SERVICE_KEY=config['ai_service_key'],BACKEND_ORIGIN='https://localhost:8443',AI_CA_FILE=str(CA),OLLAMA_ORIGIN='http://127.0.0.1:11434',AI_CHAT_MODEL=config['chat_model'],AI_CHAT_THINKING='false',AI_INTENT_THINKING='true',AI_CHAT_CONTEXT_TOKENS=str(config['chat_context_tokens']),AI_EMBEDDING_MODEL=config['embedding_model'],AI_EMBEDDING_MODEL_ID=config['embedding_model_id'],AI_EMBEDDING_DIMENSIONS=str(config['embedding_dimensions']),PYTHONDONTWRITEBYTECODE='1')
    fingerprint=source_fingerprint()
    with (PRIVATE/'ai.log').open('ab') as log:
        child=subprocess.Popen([str(PYTHON),'-m','uvicorn','--factory','assistant.app:create_app','--host','127.0.0.1','--port','8090','--no-access-log'],cwd=ROOT/'ai',env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    root=identity(child.pid)
    if not root:raise RuntimeError('AI process exited at launch')
    record={'root':root,'children':[]}
    PID.write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    deadline=time.monotonic()+30
    while time.monotonic()<deadline:
        if child.poll() is not None:raise RuntimeError('AI exited; inspect private ai.log')
        if health():
            if source_fingerprint()!=fingerprint:raise RuntimeError('AI source changed during startup; restart before verification')
            record['children']=descendants(root)
            PID.write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
            config['ai_enabled']=True
            (PRIVATE/'services.json').write_text(json.dumps(config,indent=2)+'\n',encoding='utf-8')
            ARTIFACT.write_text(json.dumps({'process':record,'source_fingerprint':fingerprint,'model_configuration':public_model_config(config),'ca_sha256':hashlib.sha256(CA.read_bytes()).hexdigest()},indent=2)+'\n',encoding='utf-8')
            return
        time.sleep(.5)
    raise RuntimeError('AI readiness deadline exceeded; process retained for inspection')

def stop(record):
    children=record.get('children',[])
    if identity(record['root']['pid'])==record['root']:children+=descendants(record['root'])
    unique={p['pid']:p for p in children}
    for item in sorted(unique.values(),key=lambda p:p['created_ticks'],reverse=True):
        if identity(item['pid'])==item:stop_owned(item)
    root=record['root']
    if identity(root['pid'])==root:stop_owned(root)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['start','status','stop']);args=parser.parse_args()
    if not PRIVATE.is_dir():raise RuntimeError('Use scripts/ai-local.ps1 to verify private log directory permissions')
    if args.action=='start':start()
    record=current()
    if args.action=='stop' and record:stop(record);record=current()
    config=settings()
    result={'generated_at':datetime.now(timezone.utc).isoformat(),'running':bool(record),'private_health_up':bool(record) and health(),'url':'http://127.0.0.1:8090','backend_origin':'https://localhost:8443','chat_model':config['chat_model'],'embedding_model_id':config['embedding_model_id'],'embedding_dimensions':config['embedding_dimensions'],'actual_model_inference_verified':False,'complete_system':False}
    result['running_source_and_configuration_match_disk']=matches_running_source()
    if result['running_source_and_configuration_match_disk']:result['source_fingerprint']=source_fingerprint()
    (ROOT/'output/local-ai-runtime-verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))

if __name__=='__main__':
    try:main()
    except Exception as error:
        print(str(error) if isinstance(error,RuntimeError) else 'Local AI operation failed; inspect private runtime logs.',file=sys.stderr);raise SystemExit(1)
