"""Actual Backend/FastAPI/Ollama/pgvector workflow with synthetic technical fixtures."""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import time
import uuid
import local_database
import local_ai

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.runtime/local-stack'
CONFIG=json.loads((PRIVATE/'services.json').read_text(encoding='utf-8'))
CA=PRIVATE/'tls/ca.pem'
TEXT='''Tài liệu kiểm thử kỹ thuật Smart Family Health, không phải hướng dẫn điều trị.
Khi cảm biến không có tiếp xúc hoặc mẫu đo không hợp lệ, ứng dụng không hiển thị nhịp tim và SpO₂ như số đo trực tiếp. Người dùng cần kiểm tra tiếp xúc cảm biến trước khi xem số đo tiếp theo. Khi mất kết nối, hệ thống phải thể hiện trạng thái mất kết nối rõ ràng và không gọi số đo cũ là dữ liệu trực tiếp. Dữ liệu tổng hợp chỉ phục vụ kiểm thử phần mềm, không chứng minh độ chính xác cảm biến.
'''
checks=[]

def check(value,name):
    if not value:raise RuntimeError('Check failed: '+name)
    checks.append(name);print('PASS '+name,flush=True)

def request(method,path,token=None,body=None,expected=200,*,raw=None,media=None):
    client=http.client.HTTPSConnection('localhost',8443,context=ssl.create_default_context(cafile=str(CA)),timeout=125)
    headers={'Accept':'application/json'}
    if token:headers['Authorization']='Bearer '+token
    if raw is not None:payload=raw;headers['Content-Type']=media
    elif body is not None:payload=json.dumps(body,ensure_ascii=False).encode();headers['Content-Type']='application/json'
    else:payload=None
    try:
        client.request(method,path,body=payload,headers=headers);response=client.getresponse();data=response.read(2*1024*1024+1)
        if len(data)>2*1024*1024:raise RuntimeError('Unexpectedly large local API result')
        if response.status!=expected:
            # Status/code only: never print bearer, password or returned health content.
            error=json.loads(data) if data else {};code=error.get('error',{}).get('code','UNKNOWN')
            raise RuntimeError(path.split('?')[0]+' returned HTTP '+str(response.status)+'/'+code+' instead of '+str(expected))
        if not data:return None
        try:return json.loads(data)
        except ValueError:return data
    finally:client.close()

def user():
    email='local-ai-'+uuid.uuid4().hex+'@example.test';password=secrets.token_urlsafe(32)
    account=request('POST','/api/auth/register',body={'email':email,'password':password,'displayName':'Kiểm thử AI tổng hợp'},expected=201)
    login=request('POST','/api/auth/login',body={'email':email,'password':password})
    return {'id':account['user_id'],'email':email,'token':login['access_token']}

def operator(email,mode):
    db=local_database.load();env=dict(os.environ,DATABASE_URL='jdbc:postgresql://127.0.0.1:'+str(db['port'])+'/family_health',DATABASE_USER='family_health',DATABASE_PASSWORD=db['app_password'])
    path=PRIVATE/'operator-smoke.log'
    with path.open('ab') as log:
        result=subprocess.run(['powershell.exe','-NoProfile','-File',str(ROOT/'scripts/knowledge-admin.ps1'),'-Email',email,'-Mode',mode],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:raise RuntimeError('Actual operator CLI failed; inspect private operator-smoke.log')

def conversation(token,question,profiles):
    c=request('POST','/api/ai/conversations',token,expected=201)
    answer=request('POST','/api/ai/conversations/'+c['conversation_id']+'/messages',token,{'question':question,'profileIds':profiles})
    return c['conversation_id'],answer

def upload(token):
    boundary='fh-smoke-'+uuid.uuid4().hex;parts=[]
    for key,value in {'title':'Kiểm thử kỹ thuật trạng thái tiếp xúc cảm biến','publisher':'Smart Family Health — synthetic test fixture','version':'LOCAL-TEST-1'}.items():
        parts.append(('--'+boundary+'\r\nContent-Disposition: form-data; name="'+key+'"\r\n\r\n'+value+'\r\n').encode())
    parts.append(('--'+boundary+'\r\nContent-Disposition: form-data; name="file"; filename="synthetic-technical.txt"\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n').encode()+TEXT.encode()+('\r\n--'+boundary+'--\r\n').encode())
    return request('POST','/api/knowledge/documents',token,expected=201,raw=b''.join(parts),media='multipart/form-data; boundary='+boundary)

def main():
    if not local_ai.matches_running_source():raise RuntimeError('Running AI is not bound to current source/configuration')
    ai_fingerprint=local_ai.source_fingerprint()
    owner=viewer=None;document=None;granted=False;report=None
    artifact=json.loads((PRIVATE/'backend-artifact.json').read_text(encoding='utf-8'))
    try:
        owner=user();viewer=user();token=owner['token']
        profile=request('POST','/api/profiles',token,{'fullName':'Hồ sơ AI tổng hợp chưa có số đo'},expected=201)['profile_id']
        cid,latest=conversation(token,'Cho tôi xem số đo nhịp tim và SpO2 mới nhất của hồ sơ đã chọn.',[profile])
        check(latest['status']=='COMPLETED' and 'chưa có số đo trực tiếp hợp lệ' in latest['content'],'Real LLM selects latest tool; empty profile yields no invented measurements')
        other=request('POST','/api/ai/conversations',viewer['token'],expected=201)['conversation_id']
        request('POST','/api/ai/conversations/'+other+'/messages',viewer['token'],{'question':'Xem số đo mới nhất','profileIds':[profile]},expected=403)
        check(True,'Running Backend denies a foreign profile before model access')
        operator(owner['email'],'grant');granted=True
        check(request('GET','/api/auth/me',token)['knowledge_admin'] is True,'Actual operator CLI grants Knowledge Admin to the synthetic account')
        document=upload(token)['document_id'];path='/api/knowledge/documents/'+document
        request('GET',path+'/file',viewer['token'],expected=403)
        check(True,'Unapproved source file is not readable by an ordinary account')
        request('POST',path+'/review',token,{'decision':'APPROVED'})
        request('POST',path+'/index',token,expected=202)
        deadline=time.monotonic()+180;metadata={}
        while time.monotonic()<deadline:
            metadata=request('GET',path,token)
            if metadata['index_state']=='INDEXED':break
            if metadata['index_state']=='FAILED':raise RuntimeError('Actual indexing failed: '+str(metadata.get('last_error_code','UNKNOWN')))
            time.sleep(1)
        check(metadata.get('index_state')=='INDEXED','Actual worker extracts TXT and stores real 768-dimensional embeddings in pgvector')
        request('GET',path+'/file',viewer['token'],expected=403)
        check(True,'Indexing alone does not publish the source')
        request('PUT',path+'/publication',token,{'effective':True})
        check(request('GET',path+'/file',viewer['token'])==TEXT.encode(),'Published technical source round-trips through authenticated HTTPS')
        rag_id,answer=conversation(viewer['token'],'Khi cảm biến không có tiếp xúc, ứng dụng nên hiển thị số đo trực tiếp như thế nào?',[])
        citations=answer.get('citations',[])
        (PRIVATE/'last-ai-workflow-response.json').write_text(json.dumps({'question':'Khi cảm biến không có tiếp xúc, ứng dụng nên hiển thị số đo trực tiếp như thế nào?','source_text':TEXT,'response':answer},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        check(answer['status']=='COMPLETED' and citations and all(c['document_id']==document for c in citations),'Real model retrieves approved pgvector chunks and returns actual source citations')
        check('[1]' in answer['content'],'Grounded response links its statements to a stored citation')
        request('PUT',path+'/publication',token,{'effective':False})
        messages=request('GET','/api/ai/conversations/'+rag_id+'/messages',viewer['token'])['items']
        hidden=next(m for m in messages if m['message_id']==answer['message_id'])
        check(hidden['status']=='SOURCE_WITHDRAWN' and not hidden.get('citations'),'Withdrawing the real source hides the saved model answer on the next read')
        request('GET',path+'/file',viewer['token'],expected=403)
        check(True,'Withdrawn source cannot still be downloaded by the reader')
        report={'generated_at':datetime.now(timezone.utc).isoformat(),'checks_passed':len(checks),'checks':checks,'actual_backend_fastapi_ollama_pgvector':True,'chat_model':CONFIG['chat_model'],'embedding_model_id':CONFIG['embedding_model_id'],'embedding_dimensions':CONFIG['embedding_dimensions'],'corpus':'one synthetic technical TXT fixture, not a medical evaluation corpus','technical_fixture_generated_answer':answer['content'],'data':'synthetic accounts/profile only, no real health data','general_medical_grounding_quality_validated':False,'physical_sensor_tested':False,'flutter_native_ui_built':False,'complete_system':False}
    finally:
        cleanup_errors=[]
        if owner:
            if document:
                try:request('PUT','/api/knowledge/documents/'+document+'/publication',owner['token'],{'effective':False})
                except Exception:cleanup_errors.append('source withdrawal')
            if granted:
                try:operator(owner['email'],'revoke')
                except Exception:cleanup_errors.append('Knowledge Admin revocation')
        for account in (owner,viewer):
            if account:
                try:request('POST','/api/auth/logout',account['token'],expected=204)
                except Exception:cleanup_errors.append('synthetic account logout')
        if cleanup_errors:raise RuntimeError('Workflow cleanup could not be verified: '+', '.join(cleanup_errors))
    if report:
        report['cleanup_commands_succeeded']=True
        report['fixture_document_id']=document
        report['fixture_assistant_message_id']=answer['message_id']
        report['backend_jar_sha256']=artifact['sha256']
        current_artifact=json.loads((PRIVATE/'backend-artifact.json').read_text(encoding='utf-8'))
        if current_artifact!=artifact:raise RuntimeError('Backend changed during the actual workflow check')
        if not local_ai.matches_running_source() or local_ai.source_fingerprint()!=ai_fingerprint:raise RuntimeError('AI source/configuration changed during the workflow')
        report['ai_source_fingerprint']=ai_fingerprint
        report['runner_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        (ROOT/'output/local-ai-workflow-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':
    try:main()
    except Exception as error:
        print(str(error) if isinstance(error,RuntimeError) else 'Actual AI workflow check failed; inspect private logs.',file=sys.stderr);raise SystemExit(1)
