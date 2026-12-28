"""Verify real PDF extraction/vector RAG/page citations/preview with a synthetic fixture."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct
import sys
import time
import traceback
import uuid
import zlib
import local_ai as ai
import local_backend as backend
import local_database as database
from live_ai_check import request, user, operator, conversation, CONFIG

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.runtime/local-stack'
RUN=uuid.uuid4().hex
RUNNER_SHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
HELPER_SHA256=hashlib.sha256((ROOT/'tools/live_ai_check.py').read_bytes()).hexdigest()
PUBLISHER='Smart Family Health - synthetic PDF verification fixture'
TITLE='Synthetic technical PDF: no-contact display behavior'
VERSION='PDF-LOCAL-1'
QUESTION='When sensor contact is absent, how should the application display live readings?'
LINES=(
    'SYNTHETIC TECHNICAL SOFTWARE FIXTURE',
    'When sensor contact is absent, the application must not display',
    'heart rate or SpO2 as live readings. The application shows a',
    'no-contact state and marks the live measurement as unavailable.',
    'It must not present a previously cached measurement as current live data.',
    'These statements describe software display behavior only,',
    'not medical advice or evidence of sensor accuracy.',
)
CHECKS=[]
AUDIT={'cleanup_database_verified':False}


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def check(value,label):
    if not value:raise RuntimeError('Check failed: '+label)
    CHECKS.append(label);print('PASS '+label,flush=True)


def pdf_fixture():
    """A text-free cover and text on page two test real, preserved page numbering.

    Fixed ASCII/standard Helvetica needs no external font, image, PDF library,
    network resource, executable content, encryption or third-party document.
    """
    def stream(data):return b'<< /Length '+str(len(data)).encode()+b' >>\nstream\n'+data+b'\nendstream'
    text=b'BT /F1 11 Tf 50 742 Td 16 TL\n'
    for line in LINES:
        escaped=line.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')
        text+=b'('+escaped.encode('ascii')+b') Tj T*\n'
    text+=b'ET'
    objects=[
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Count 2 /Kids [3 0 R 5 0 R] >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << >> /Contents 4 0 R >>',
        stream(b'0.8 0.1 0.1 rg 50 50 512 692 re f'),
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 7 0 R >> >> /Contents 6 0 R >>',
        stream(text),
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
    ]
    result=bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n');offsets=[0]
    for index,obj in enumerate(objects,1):
        offsets.append(len(result));result+=str(index).encode()+b' 0 obj\n'+obj+b'\nendobj\n'
    start=len(result);result+=b'xref\n0 8\n0000000000 65535 f \n'
    for offset in offsets[1:]:result+=f'{offset:010d} 00000 n \n'.encode()
    result+=b'trailer\n<< /Size 8 /Root 1 0 R >>\nstartxref\n'+str(start).encode()+b'\n%%EOF\n'
    return bytes(result)


def upload_pdf(token,content):
    boundary='fh-pdf-'+RUN;parts=[]
    for key,value in {'title':TITLE,'publisher':PUBLISHER,'version':VERSION}.items():
        parts.append(('--'+boundary+'\r\nContent-Disposition: form-data; name="'+key+'"\r\n\r\n'+value+'\r\n').encode())
    parts.append(('--'+boundary+'\r\nContent-Disposition: form-data; name="file"; filename="synthetic-technical.pdf"\r\nContent-Type: application/pdf\r\n\r\n').encode()+content+('\r\n--'+boundary+'--\r\n').encode())
    return request('POST','/api/knowledge/documents',token,expected=201,raw=b''.join(parts),media='multipart/form-data; boundary='+boundary)


def png_dimensions(value):
    if not isinstance(value,bytes) or value[:8]!=b'\x89PNG\r\n\x1a\n':raise RuntimeError('Preview is not PNG')
    position=8;dimensions=None;data_chunks=0;ended=False
    while position<len(value):
        if position+12>len(value):raise RuntimeError('Truncated PNG')
        size=struct.unpack('>I',value[position:position+4])[0]
        name=value[position+4:position+8];end=position+8+size
        if end+4>len(value) or zlib.crc32(value[position+4:end])!=struct.unpack('>I',value[end:end+4])[0]:raise RuntimeError('Invalid PNG chunk/checksum')
        if name==b'IHDR':
            if position!=8 or size!=13:raise RuntimeError('Invalid PNG header')
            dimensions=struct.unpack('>II',value[position+8:position+16])
        if name==b'IDAT' and size:data_chunks+=1
        position=end+4
        if name==b'IEND':ended=size==0 and position==len(value);break
    if not dimensions or not ended or not data_chunks:raise RuntimeError('Incomplete PNG image')
    return dimensions


def main():
    if not backend.record() or not backend.health() or not ai.matches_running_source():raise RuntimeError('Start the current project Backend/AI before this check')
    fingerprint=ai.source_fingerprint()
    artifact=json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))
    owner=viewer=None;document=None;admin=False;report=None
    pdf=pdf_fixture();(ROOT/'output/pdf-rag-fixture.pdf').write_bytes(pdf)
    try:
        owner=user();viewer=user();token=owner['token']
        operator(owner['email'],'grant');admin=True
        check(request('GET','/api/auth/me',token)['knowledge_admin'] is True,'Operator grants temporary Knowledge Admin to the exact synthetic account')
        document=upload_pdf(token,pdf)['document_id'];path='/api/knowledge/documents/'+document
        request('GET',path+'/file',viewer['token'],expected=403)
        request('GET',path+'/preview',viewer['token'],expected=403)
        check(True,'Unapproved PDF source and preview are denied to the reader')
        request('POST',path+'/review',token,{'decision':'APPROVED'})
        request('POST',path+'/index',token,expected=202)
        deadline=time.monotonic()+180;metadata={}
        while time.monotonic()<deadline:
            metadata=request('GET',path,token)
            if metadata['index_state']=='INDEXED':break
            if metadata['index_state']=='FAILED':raise RuntimeError('PDF indexing failed: '+str(metadata.get('last_error_code','UNKNOWN')))
            time.sleep(1)
        rows=database.sql(database.load(),"SELECT source_page,vector_dims(embedding),embedding_dimensions FROM document_chunks WHERE document_id='"+str(uuid.UUID(document))+"'::uuid ORDER BY chunk_index;",'family_health',app=True)
        check(metadata.get('index_state')=='INDEXED' and rows=='2|768|768','Real PDF extraction skips the text-free cover and stores a page-two typed 768-dimensional vector')
        request('GET',path+'/file',viewer['token'],expected=403)
        request('GET',path+'/preview',viewer['token'],expected=403)
        check(True,'PDF indexing alone does not publish the source or preview')
        request('PUT',path+'/publication',token,{'effective':True})
        check(request('GET',path+'/file',viewer['token'])==pdf,'Published PDF bytes round-trip exactly through authenticated HTTPS')
        preview=request('GET',path+'/preview',viewer['token'])
        check(preview['media_type']=='application/pdf' and preview['page_count']==2,'Authorized PDF preview reports both actual source pages')
        first=request('GET',path+'/preview/pages/1',viewer['token'])
        second=request('GET',path+'/preview/pages/2',viewer['token'])
        check(png_dimensions(first)==(918,1188) and png_dimensions(second)==(918,1188) and first!=second,'Backend renders two distinct bounded PNG pages with valid image checksums')
        (ROOT/'output/pdf-rag-page-2.png').write_bytes(second)
        started=time.monotonic();cid,answer=conversation(viewer['token'],QUESTION,[]);elapsed=time.monotonic()-started
        (PRIVATE/('pdf-rag-response-'+RUN+'.json')).write_text(json.dumps({'question':QUESTION,'response':answer},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        citations=answer.get('citations',[])
        check(answer['status']=='COMPLETED' and bool(citations) and '[1]' in answer['content'] and all(c['document_id']==document and c['source_page']==2 and c['version']==VERSION for c in citations),'Real model answers from approved PDF content with citations to actual page two')
        actual_ids={row for row in database.sql(database.load(),"SELECT chunk_id FROM document_chunks WHERE document_id='"+str(uuid.UUID(document))+"'::uuid AND source_page=2;",'family_health',app=True).splitlines()}
        check(all(str(uuid.UUID(c['chunk_id'])) in actual_ids for c in citations),'Every model citation maps to the exact stored PDF page-two chunk')
        request('PUT',path+'/publication',token,{'effective':False})
        messages=request('GET','/api/ai/conversations/'+cid+'/messages',viewer['token'])['items']
        hidden=next(m for m in messages if m['message_id']==answer['message_id'])
        check(hidden['status']=='SOURCE_WITHDRAWN' and not hidden.get('citations'),'Withdrawing the PDF hides its saved model answer and citations')
        for suffix in ('/file','/preview','/preview/pages/2'):request('GET',path+suffix,viewer['token'],expected=403)
        check(True,'Withdrawn PDF file, preview metadata and rendered page are denied')
        report={'generated_at':datetime.now(timezone.utc).isoformat(),'checks_passed':len(CHECKS),'checks':CHECKS,'actual_backend_fastapi_ollama_pgvector_pdf':True,'actual_model_questions':1,'question_seconds':round(elapsed,2),'source_pdf_pages':2,'source_text_pages':[2],'citation_pages':sorted({c['source_page'] for c in citations}),'source_pdf_sha256':hashlib.sha256(pdf).hexdigest(),'preview_page_2_sha256':hashlib.sha256(second).hexdigest(),'chat_model':CONFIG['chat_model'],'embedding_model_id':CONFIG['embedding_model_id'],'backend_jar_sha256':artifact['sha256'],'ai_source_fingerprint':fingerprint,'runner_sha256':RUNNER_SHA256,'helper_sha256':HELPER_SHA256,'corpus':'one synthetic English technical PDF with a text-free cover and page-two text; not a medical corpus','general_medical_grounding_quality_validated':False,'scanned_pdf_ocr_verified':False,'native_ui_tested':False,'physical_sensor_tested':False,'complete_system':False}
    finally:
        errors=[]
        if owner:
            if document:
                try:request('PUT','/api/knowledge/documents/'+document+'/publication',owner['token'],{'effective':False})
                except Exception:errors.append('PDF source withdrawal')
            if admin:
                try:operator(owner['email'],'revoke')
                except Exception:errors.append('temporary admin revocation')
        for account in (owner,viewer):
            if account:
                try:request('POST','/api/auth/logout',account['token'],expected=204)
                except Exception:errors.append('synthetic account logout')
        if owner and viewer:
            try:
                ids=','.join("'"+str(uuid.UUID(a['id']))+"'::uuid" for a in (owner,viewer))
                actual=database.sql(database.load(),"SELECT count(*),bool_and(NOT knowledge_admin),(SELECT count(*) FROM auth_sessions WHERE user_id IN ("+ids+") AND revoked_at IS NULL AND expires_at>now()) FROM user_accounts WHERE user_id IN ("+ids+") AND email LIKE 'local-ai-%@example.test';",'family_health',app=True)
                if actual!='2|t|0':raise RuntimeError('Synthetic admin/session cleanup was not confirmed')
                if document:
                    actual=database.sql(database.load(),"SELECT effective FROM knowledge_documents WHERE document_id='"+str(uuid.UUID(document))+"'::uuid AND publisher='"+PUBLISHER+"';",'family_health',app=True)
                    if actual!='f':raise RuntimeError('PDF source withdrawal was not confirmed')
                AUDIT['cleanup_database_verified']=True
            except Exception:errors.append('database cleanup audit')
        if errors:raise RuntimeError('PDF fixture cleanup failed: '+', '.join(errors))
    if report:
        if not AUDIT['cleanup_database_verified']:raise RuntimeError('Missing PDF cleanup evidence')
        if json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))!=artifact or not ai.matches_running_source() or ai.source_fingerprint()!=fingerprint:raise RuntimeError('Runtime source/configuration changed during the PDF workflow')
        if digest(Path(__file__))!=RUNNER_SHA256 or digest(ROOT/'tools/live_ai_check.py')!=HELPER_SHA256:raise RuntimeError('PDF workflow code changed during execution')
        report['fixture_cleanup_database_verified']=True
        (ROOT/'output/local-pdf-rag-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    try:main()
    except Exception as error:
        (PRIVATE/('pdf-rag-error-'+RUN+'.log')).write_text(''.join(traceback.format_exception(error)),encoding='utf-8')
        history=ROOT/'output/model-evaluations';history.mkdir(exist_ok=True)
        failure={'generated_at':datetime.now(timezone.utc).isoformat(),'status':'FAILED','checks_passed':len(CHECKS),'checks':CHECKS,'runner_sha256':RUNNER_SHA256,'fixture_cleanup_database_verified':AUDIT['cleanup_database_verified'],'error':str(error) if isinstance(error,RuntimeError) else type(error).__name__,'data':'synthetic technical PDF/accounts only','complete_system':False}
        (history/('pdf-workflow-'+RUN+'.json')).write_text(json.dumps(failure,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(failure['error'],file=sys.stderr);raise SystemExit(1)
