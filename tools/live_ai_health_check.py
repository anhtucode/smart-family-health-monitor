"""Actual local model statistics/comparison/hybrid checks with controlled MQTT fixtures only."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import traceback
import uuid
import local_backend as backend
import local_database as database
import local_mqtt as mqtt
import local_ai
from live_ai_check import request, user, conversation, operator, upload, CONFIG
from live_iot_check import provision, publish, until, remove_credentials

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.runtime/local-stack'
RUN=uuid.uuid4().hex
RUNNER_SHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
CHECKS=[]
RESPONSES=[]
CLEANUP={'database_and_broker_verified':False}

def check(value,message):
    if not value:raise RuntimeError('Check failed: '+message)
    CHECKS.append(message);print('PASS '+message,flush=True)

def stamp(value):return value.isoformat(timespec='seconds').replace('+00:00','Z')

def intervals(text):
    found=re.findall(r'Từ (\S+) đến trước (\S+): ',text)
    return [(datetime.fromisoformat(a.replace('Z','+00:00')),datetime.fromisoformat(b.replace('Z','+00:00'))) for a,b in found]

def completed(answer):return answer.get('status')=='COMPLETED'

def has_summary(answer,valid,total,hr,spo2):
    text=answer.get('content','')
    return completed(answer) and f'{valid}/{total} mẫu hợp lệ.' in text and f'Nhịp tim trung bình {hr} bpm; SpO₂ trung bình {spo2}%.' in text

def ask(token,question,profile):
    started=time.monotonic();conversation_id,answer=conversation(token,question,[profile])
    RESPONSES.append({'question':question,'conversation_id':conversation_id,'response':answer,'seconds':round(time.monotonic()-started,2)})
    (PRIVATE/('ai-health-responses-'+RUN+'.json')).write_text(json.dumps(RESPONSES,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return conversation_id,answer

def tool(token,name,profile,start,end,**extra):
    return request('POST','/api/ai/tools/'+name,token,{'profileId':profile,'from':stamp(start),'to':stamp(end),**extra})['data']

def main():
    owner=viewer=None;profile=None;device=None;connection=None;connection_id=None
    assigned=False;enrolled=False;admin=False;granted=False;document=None;report=None
    export=PRIVATE/('ai-health-device-'+RUN+'.json')
    artifact=json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))
    if not artifact.get('mqtt_enabled') or not artifact.get('ai_enabled') or not backend.health() or not mqtt.current():raise RuntimeError('Start the actual local AI/MQTT/Backend stack first')
    if not local_ai.matches_running_source():raise RuntimeError('Restart the project AI service so its process is bound to the current source before testing')
    ai_fingerprint=local_ai.source_fingerprint()
    try:
        owner=user();viewer=user();token=owner['token']
        profile=request('POST','/api/profiles',token,{'fullName':'Hồ sơ AI kiểm thử số học bằng dữ liệu MQTT tổng hợp'},expected=201)['profile_id']
        device=provision(export)
        request('POST','/api/devices/claim',token,{'token':device['enrollment_token']})
        request('POST','/api/devices/'+device['device_id']+'/assignments',token,{'profileId':profile},expected=201);assigned=True
        mqtt.enroll(export);enrolled=True;time.sleep(.5)
        connection=mqtt.mqtt_connect(device['device_id'],device['mqtt_password']);connection_id=str(uuid.uuid4())
        def status(state):
            publish(connection,'devices/'+device['device_id']+'/status',{'schema_version':1,'device_id':device['device_id'],'connection_id':connection_id,'connection_state':state,'occurred_at':datetime.now(timezone.utc).isoformat(),'firmware_version':'CONTROLLED-AI-ARITHMETIC-FIXTURE'})
        def monitoring():return request('GET','/api/profiles/'+profile+'/monitoring',token)
        def command(kind):
            value=request('POST','/api/profiles/'+profile+'/monitoring/'+kind,token,expected=202)
            # This arithmetic fixture constructs its own ACK from its owner command
            # response. Full command subscription is covered separately by the
            # Java simulator/Mosquitto workflow, not claimed by this test.
            publish(connection,'devices/'+device['device_id']+'/events',{'schema_version':1,'device_id':device['device_id'],'command_id':value['command_id'],'assignment_id':value['assignment_id'],'session_id':value['requested_session_id'],'accepted':True,'occurred_at':datetime.now(timezone.utc).isoformat()})
            until(lambda:request('GET','/api/monitoring/commands/'+value['command_id'],token),lambda c:c['state']=='ACKNOWLEDGED')
            return value
        status('ONLINE');until(monitoring,lambda state:state['connection_state']=='ONLINE')
        start=command('start');a_from=datetime.now(timezone.utc).replace(microsecond=0)-timedelta(seconds=1)
        sequence=0
        def measurement(hr,spo2,quality='VALID',contact=True):
            nonlocal sequence
            payload={'schema_version':1,'device_id':device['device_id'],'assignment_id':start['assignment_id'],'session_id':start['requested_session_id'],'message_id':'AI-MATH-'+RUN+'-'+str(sequence),'sequence_no':sequence,'measured_at':datetime.now(timezone.utc).isoformat(),'heart_rate':hr,'spo2':spo2,'quality':quality,'contact_detected':contact}
            publish(connection,'devices/'+device['device_id']+'/telemetry/measurements',payload);sequence+=1
        for row in [(60,98,'VALID',True),(80,96,'VALID',True),(240,1,'INVALID',True),(None,None,'INVALID',False),(120,90,'UNCERTAIN',True)]:measurement(*row)
        split=datetime.now(timezone.utc).replace(microsecond=0)+timedelta(seconds=1)
        until(lambda:tool(token,'getHealthStatistics',profile,a_from,split),lambda stats:stats['observed_count']==5)
        remaining=(split-datetime.now(timezone.utc)).total_seconds()
        if remaining>0:time.sleep(remaining+.02)
        measurement(90,97);measurement(110,99)
        b_to=datetime.now(timezone.utc).replace(microsecond=0)+timedelta(seconds=1)
        until(lambda:tool(token,'getHealthStatistics',profile,split,b_to),lambda stats:stats['observed_count']==2)
        command('stop');status('OFFLINE');connection.sendall(b'\xe0\x00');connection.close();connection=None
        stats_a=tool(token,'getHealthStatistics',profile,a_from,split)
        stats_b=tool(token,'getHealthStatistics',profile,split,b_to)
        check(stats_a['observed_count']==5 and stats_a['valid_count']==2 and stats_a['heart_rate_avg']==70 and stats_a['spo2_avg']==97 and stats_a['excluded_count']==3,'Actual MQTT fixture statistics exclude invalid, uncertain and no-contact samples')
        check(stats_b['valid_count']==2 and stats_b['heart_rate_avg']==100 and stats_b['spo2_avg']==98,'Second actual MQTT period has independently known sample means')
        expected=tool(token,'compareHealthPeriods',profile,a_from,split,periodBFrom=stamp(split),periodBTo=stamp(b_to))
        check(expected['comparable'] and expected['delta_b_minus_a']=={'heart_rate_avg':30.0,'spo2_avg':1.0},'Actual Backend compares periods as B minus A without model arithmetic')
        request('PUT','/api/profiles/'+profile+'/grants',token,{'viewerEmail':viewer['email'],'canViewHealth':True,'canReceiveAlert':False,'canManageAlert':False,'canManageProfile':False,'canManageDevice':False});granted=True
        _,answer=ask(token,f'Thống kê nhịp tim và SpO₂ của hồ sơ đã chọn từ {stamp(a_from)} đến trước {stamp(split)}. Cho biết số mẫu hợp lệ và giá trị trung bình.',profile)
        check(has_summary(answer,2,5,'70','97') and intervals(answer['content'])==[(a_from,split)] and 'Diễn giải:\n' in answer['content'] and not answer.get('citations'),'Real LLM selects statistics, receives computed results and narrates while exact period A values remain intact')
        _,answer=ask(token,f'So sánh nhịp tim và SpO₂ trung bình của hồ sơ đã chọn: giai đoạn A từ {stamp(a_from)} đến trước {stamp(split)}, giai đoạn B từ {stamp(split)} đến trước {stamp(b_to)}.',profile)
        text=answer.get('content','')
        check(completed(answer) and intervals(text)==[(a_from,split),(split,b_to)] and 'Chênh lệch B − A: nhịp tim 30 bpm, SpO₂ 1 điểm phần trăm.' in text and 'Diễn giải:\n' in text,'Real LLM selects comparison, receives results and preserves exact periods and Backend-computed deltas')
        before=datetime.now(timezone.utc)
        viewer_conversation,viewer_answer=ask(viewer['token'],'Trong 7 ngày qua, nhịp tim và SpO₂ trung bình của hồ sơ đã chọn là bao nhiêu?',profile)
        after=datetime.now(timezone.utc);ranges=intervals(viewer_answer.get('content',''))
        rolling_ok=len(ranges)==1 and ranges[0][1]-ranges[0][0]==timedelta(days=7) and before-timedelta(seconds=5)<=ranges[0][1]<=after+timedelta(seconds=5)
        check(has_summary(viewer_answer,4,7,'85','97.5') and rolling_ok,'Real LLM resolves the seven-day request and reads granted historical data after monitoring stops')
        operator(owner['email'],'grant');admin=True
        document=upload(token)['document_id'];path='/api/knowledge/documents/'+document
        request('POST',path+'/review',token,{'decision':'APPROVED'});request('POST',path+'/index',token,expected=202)
        until(lambda:request('GET',path,token),lambda d:d['index_state']=='INDEXED',seconds=180)
        request('PUT',path+'/publication',token,{'effective':True})
        hybrid_conversation,hybrid=ask(token,f'Tính nhịp tim và SpO₂ trung bình của hồ sơ đã chọn từ {stamp(a_from)} đến trước {stamp(b_to)}. Đồng thời giải thích theo tài liệu: khi cảm biến không tiếp xúc, ứng dụng phải hiển thị số đo trực tiếp như thế nào?',profile)
        citations=hybrid.get('citations',[])
        check(has_summary(hybrid,4,7,'85','97.5') and intervals(hybrid['content'])==[(a_from,b_to)] and bool(citations) and all(c['document_id']==document for c in citations),'Actual hybrid combines Backend sample means with real-model retrieval and approved technical citations')
        request('PUT',path+'/publication',token,{'effective':False})
        hidden=next(m for m in request('GET','/api/ai/conversations/'+hybrid_conversation+'/messages',token)['items'] if m['message_id']==hybrid['message_id'])
        check(hidden['status']=='SOURCE_WITHDRAWN' and not hidden.get('citations'),'Withdrawing the source also hides the saved hybrid answer')
        request('DELETE','/api/profiles/'+profile+'/grants/'+viewer['id'],token,expected=204);granted=False
        hidden=next(m for m in request('GET','/api/ai/conversations/'+viewer_conversation+'/messages',viewer['token'])['items'] if m['message_id']==viewer_answer['message_id'])
        check(hidden['status']=='REDACTED','Revoking the grant hides the saved statistics answer containing actual fixture values')
        request('POST','/api/ai/tools/getHealthStatistics',viewer['token'],{'profileId':profile,'from':stamp(a_from),'to':stamp(b_to)},expected=403)
        check(True,'Revoked viewer cannot read statistics through the actual business-tool boundary')
        report={'generated_at':datetime.now(timezone.utc).isoformat(),'checks_passed':len(CHECKS),'checks':CHECKS,'actual_backend_mqtt_postgresql_ollama_pgvector':True,'actual_model_questions':len(RESPONSES),'model_question_seconds':[r['seconds'] for r in RESPONSES],'chat_model':CONFIG['chat_model'],'embedding_model_id':CONFIG['embedding_model_id'],'backend_jar_sha256':artifact['sha256'],'runner_sha256':RUNNER_SHA256,'synthetic_observed_samples':7,'synthetic_valid_samples':4,'period_a_means':{'heart_rate':70,'spo2':97},'period_b_means':{'heart_rate':100,'spo2':98},'combined_means':{'heart_rate':85,'spo2':97.5},'fixture_type':'controlled MQTT measurement/ACK fixture; full command subscription tested separately in local-iot-workflow-verification.json','corpus':'one synthetic technical TXT, not a medical knowledge corpus','general_medical_grounding_quality_validated':False,'physical_sensor_tested':False,'native_ui_tested':False,'complete_system':False}
    finally:
        errors=[]
        if connection:
            try:
                publish(connection,'devices/'+device['device_id']+'/status',{'schema_version':1,'device_id':device['device_id'],'connection_id':connection_id,'connection_state':'OFFLINE','occurred_at':None,'firmware_version':None})
            except Exception:pass
            connection.close()
        if owner:
            if assigned:
                try:
                    until(lambda:request('GET','/api/profiles/'+profile+'/monitoring',owner['token']),lambda d:not d.get('session') or d['session']['state']!='ACTIVE',seconds=40)
                    request('DELETE','/api/devices/'+device['device_id']+'/assignment',owner['token'],expected=204)
                except Exception:errors.append('synthetic assignment/session cleanup')
            if document:
                try:request('PUT','/api/knowledge/documents/'+document+'/publication',owner['token'],{'effective':False})
                except Exception:errors.append('technical source withdrawal')
            if admin:
                try:operator(owner['email'],'revoke')
                except Exception:errors.append('temporary Knowledge Admin revocation')
            if granted:
                try:request('DELETE','/api/profiles/'+profile+'/grants/'+viewer['id'],owner['token'],expected=204)
                except Exception:errors.append('viewer grant revocation')
        for account in (owner,viewer):
            if account:
                try:request('POST','/api/auth/logout',account['token'],expected=204)
                except Exception:errors.append('synthetic account logout')
        if enrolled:
            try:remove_credentials([device['device_id']])
            except Exception:errors.append('synthetic broker account removal')
        if owner and viewer:
            try:
                ids=','.join("'"+str(uuid.UUID(a['id']))+"'::uuid" for a in (owner,viewer))
                query="SELECT count(*),bool_and(NOT u.knowledge_admin),(SELECT count(*) FROM auth_sessions s WHERE s.user_id IN ("+ids+") AND s.revoked_at IS NULL AND s.expires_at>now()) FROM user_accounts u WHERE u.user_id IN ("+ids+") AND u.email LIKE 'local-ai-%@example.test';"
                if database.sql(database.load(),query,'family_health',app=True)!='2|t|0':raise RuntimeError('Synthetic user/admin/session cleanup was not confirmed')
                if device:
                    d=str(uuid.UUID(device['device_id']))
                    if database.sql(database.load(),"SELECT count(*) FROM device_assignments a WHERE a.device_id='"+d+"'::uuid AND a.ended_at IS NULL;",'family_health',app=True)!='0' or d in mqtt.settings()['accounts']:raise RuntimeError('Synthetic device cleanup was not confirmed')
                if document and database.sql(database.load(),"SELECT effective FROM knowledge_documents WHERE document_id='"+str(uuid.UUID(document))+"'::uuid;",'family_health',app=True)!='f':raise RuntimeError('Synthetic source remained published')
            except Exception:errors.append('database/broker cleanup audit')
        if export.exists():export.unlink()
        if errors:raise RuntimeError('Health AI fixture cleanup failed: '+', '.join(errors))
        CLEANUP['database_and_broker_verified']=bool(owner and viewer)
    if report:
        if json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))!=artifact:raise RuntimeError('Backend changed during the actual-model check')
        report['fixture_database_and_broker_cleanup_verified']=True
        if not local_ai.matches_running_source() or local_ai.source_fingerprint()!=ai_fingerprint:raise RuntimeError('AI source/model configuration changed during the actual-model workflow')
        report['ai_source_fingerprint']=ai_fingerprint
        (ROOT/'output/local-ai-health-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':
    try:main()
    except Exception as error:
        (PRIVATE/('ai-health-error-'+RUN+'.log')).write_text(''.join(traceback.format_exception(error)),encoding='utf-8')
        history=ROOT/'output/model-evaluations';history.mkdir(exist_ok=True)
        failure={'generated_at':datetime.now(timezone.utc).isoformat(),'status':'FAILED','checks_passed':len(CHECKS),'checks':CHECKS,'actual_model_responses':len(RESPONSES),'runner_sha256':RUNNER_SHA256,'error':str(error) if isinstance(error,RuntimeError) else type(error).__name__,'data':'synthetic MQTT samples and one technical TXT fixture only','complete_system':False}
        failure['fixture_database_and_broker_cleanup_verified']=CLEANUP['database_and_broker_verified']
        (history/('health-workflow-'+RUN+'.json')).write_text(json.dumps(failure,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(str(error) if isinstance(error,RuntimeError) else 'Actual health AI check failed; inspect private diagnostic logs.',file=sys.stderr);raise SystemExit(1)
