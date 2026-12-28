"""Actual Mosquitto/TLS -> packaged Backend -> PostgreSQL/raw -> REST/Dart WSS, synthetic only."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import ssl
import struct
import subprocess
import sys
import time
import traceback
import uuid
import local_backend as backend
import local_database as database
import local_mqtt as mqtt
from live_ai_check import request

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.runtime/local-stack'
CHECKS=[]

def check(value,message):
    if not value:raise RuntimeError('Check failed: '+message)
    CHECKS.append(message);print('PASS '+message,flush=True)

def until(read,predicate,seconds=25):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        value=read()
        if predicate(value):return value
        time.sleep(.5)
    raise RuntimeError('Timed out waiting for the synthetic device workflow')

def user():
    email='local-iot-'+uuid.uuid4().hex+'@example.test';password=secrets.token_urlsafe(32)
    account=request('POST','/api/auth/register',body={'email':email,'password':password,'displayName':'Kiểm thử IoT mô phỏng'},expected=201)
    login=request('POST','/api/auth/login',body={'email':email,'password':password})
    return {'id':account['user_id'],'token':login['access_token']}

def java():
    return Path(json.loads((ROOT/'.tools/toolchain.json').read_text(encoding='utf-8'))['java_home'])/'bin/java.exe'

def provision(path):
    config=database.load();artifact=json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))
    env=dict(os.environ,DATABASE_URL='jdbc:postgresql://127.0.0.1:'+str(config['port'])+'/family_health',DATABASE_USER='family_health',DATABASE_PASSWORD=config['app_password'],SERVER_ADDRESS='127.0.0.1',SERVER_SSL_ENABLED='false',AI_ENABLED='false',MQTT_ENABLED='false')
    args=[str(java()),'-Xmx256m','-jar',str(ROOT/artifact['path']),'--server.port=0','--app.mqtt.enabled=false','--app.monitoring.jobs-enabled=false','--app.notifications.jobs-enabled=false','--app.realtime.jobs-enabled=false','--app.knowledge.jobs-enabled=false','--app.provision.serial=LOCAL-SYNTHETIC-'+uuid.uuid4().hex,'--app.provision.output='+str(path),'--app.mqtt.uri=ssl://localhost:'+str(mqtt.PORT),'--app.mqtt.ca-file='+str(backend.CA)]
    with (PRIVATE/'iot-operator.log').open('ab') as log:
        result=subprocess.run(args,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,timeout=90,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:raise RuntimeError('Actual provisioning CLI failed; inspect private iot-operator.log')
    return json.loads(path.read_text(encoding='utf-8'))

def publish(connection,topic,payload):
    body=topic.encode();data=struct.pack('!H',len(body))+body+b'\x00\x01'+json.dumps(payload).encode()
    length=len(data);encoded=bytearray()
    while True:
        digit=length%128;length//=128;encoded.append(digit|(128 if length else 0))
        if not length:break
    connection.sendall(b'\x32'+bytes(encoded)+data)
    try:connection.recv(4)
    except OSError:pass

def remove_credentials(devices):
    config=mqtt.settings()
    for device in devices:config['accounts'].pop(device,None)
    mqtt.CONFIG.write_text(json.dumps(config,indent=2)+'\n',encoding='utf-8')
    mqtt.prepare(config)
    record=mqtt.current()
    if record:mqtt.run(['mosquitto_signal.exe','-p',str(record['pid']),'config-reload'])

def main():
    account=None;exports=[];assigned=[];enrolled=[];simulator=None;stream=None;report=None
    artifact=json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))
    if not artifact.get('mqtt_enabled') or not mqtt.current() or not backend.health():raise RuntimeError('Start local MQTT, then restart the project Backend first')
    try:
        config=mqtt.settings()
        try:
            connection=mqtt.mqtt_connect('health-probe',config['accounts']['health-probe'],context=ssl.create_default_context())
            connection.close();raise RuntimeError('Broker accepted an untrusted development CA')
        except ssl.SSLCertVerificationError:check(True,'Actual MQTT TLS rejects an untrusted CA')
        try:
            connection=mqtt.mqtt_connect('health-probe','wrong-'+secrets.token_urlsafe(24))
            connection.close();raise RuntimeError('Broker accepted an incorrect password')
        except RuntimeError as error:
            if str(error)!='MQTT authentication rejected':raise
            check(True,'Actual broker refuses an incorrect password')
        account=user();token=account['token']
        devices=[];profiles=[]
        for index in range(2):
            path=PRIVATE/('iot-fixture-'+uuid.uuid4().hex+'.json');exports.append(path)
            device=provision(path);devices.append(device)
            request('POST','/api/devices/claim',token,{'token':device['enrollment_token']})
            profile=request('POST','/api/profiles',token,{'fullName':'Hồ sơ IoT mô phỏng '+str(index+1)},expected=201)['profile_id'];profiles.append(profile)
            request('POST','/api/devices/'+device['device_id']+'/assignments',token,{'profileId':profile},expected=201);assigned.append(device['device_id'])
        mqtt.enroll(exports[0]);enrolled.append(devices[0]['device_id'])
        time.sleep(.5)
        def monitoring(profile):return request('GET','/api/profiles/'+profile+'/monitoring',token)
        connection=mqtt.mqtt_connect(devices[0]['device_id'],devices[0]['mqtt_password'])
        try:
            status={'schema_version':1,'device_id':devices[0]['device_id'],'connection_id':str(uuid.uuid4()),'connection_state':'ONLINE','occurred_at':datetime.now(timezone.utc).isoformat(),'firmware_version':'LOCAL-ACL-SYNTHETIC'}
            publish(connection,'devices/'+devices[0]['device_id']+'/status',status)
            until(lambda:monitoring(profiles[0]),lambda m:m['connection_state']=='ONLINE')
            check(True,'Provisioned account can publish its own status through Mosquitto to Backend')
            status.update(device_id=devices[1]['device_id'],connection_id=str(uuid.uuid4()),occurred_at=datetime.now(timezone.utc).isoformat())
            publish(connection,'devices/'+devices[1]['device_id']+'/status',status)
            time.sleep(2)
            check(monitoring(profiles[1])['connection_state']=='OFFLINE' and monitoring(profiles[1])['last_seen_at'] is None,'Broker ACL prevents a device from making another device appear online')
        finally:connection.close()
        simulator_args=[str(java()),'-Xms32m','-Xmx128m','-Dloader.main=vn.familyhealth.simulator.DeviceSimulator','-cp',str(ROOT/artifact['path']),'org.springframework.boot.loader.launch.PropertiesLauncher',str(exports[0])]
        with (PRIVATE/'iot-simulator.log').open('ab') as log:
            child=subprocess.Popen(simulator_args,cwd=ROOT,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        simulator=backend.identity(child.pid)
        if not simulator:raise RuntimeError('Synthetic simulator exited at launch')
        until(lambda:monitoring(profiles[0]),lambda m:m.get('firmware_version')=='SIMULATOR-SYNTHETIC-1' and m['connection_state']=='ONLINE')
        start=request('POST','/api/profiles/'+profiles[0]+'/monitoring/start',token,expected=202)
        until(lambda:request('GET','/api/monitoring/commands/'+start['command_id'],token),lambda c:c['state']=='ACKNOWLEDGED')
        check(monitoring(profiles[0])['session']['state']=='ACTIVE','Actual START command and device ACK create the monitoring session')
        latest=until(lambda:request('GET','/api/profiles/'+profiles[0]+'/measurements/latest',token),lambda d:d['data_state']=='CURRENT')
        check(latest['live_measurement']['quality']=='VALID','Synthetic device measurements traverse broker, Backend and PostgreSQL to REST')
        stream=PRIVATE/('iot-stream-'+uuid.uuid4().hex+'.json')
        stream.write_text(json.dumps({'token':token,'profile_id':profiles[0]}),encoding='utf-8')
        result=subprocess.run(['powershell.exe','-NoProfile','-File',str(ROOT/'scripts/dart.ps1'),'run','tools/live_iot_stream_check.dart',str(stream)],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            (PRIVATE/'iot-stream-error.log').write_bytes(result.stdout);raise RuntimeError('Actual Dart WSS check failed; inspect private iot-stream-error.log')
        check(True,'Actual application Dart API reads the synthetic live measurement over WSS')
        raw='/api/profiles/'+profiles[0]+'/ppg/recordings?sessionId='+start['requested_session_id']
        recordings=until(lambda:request('GET',raw,token),lambda rows:bool(rows and rows[0]['chunks']))
        chunk=next(c for c in recordings[0]['chunks'] if c['storage_state']=='STORED')
        decoded=request('GET','/api/profiles/'+profiles[0]+'/ppg/chunks/'+chunk['chunk_id']+'/samples',token)
        raw_bytes=b''.join(struct.pack('!II',sample['red'],sample['ir']) for sample in decoded['samples'])
        check(len(decoded['samples'])==chunk['sample_count'] and hashlib.sha256(raw_bytes).hexdigest()==decoded['checksum']==chunk['checksum'],'Raw PPG round-trips through file storage with an independently recomputed checksum')
        stop=request('POST','/api/profiles/'+profiles[0]+'/monitoring/stop',token,expected=202)
        until(lambda:request('GET','/api/monitoring/commands/'+stop['command_id'],token),lambda c:c['state']=='ACKNOWLEDGED')
        check(monitoring(profiles[0])['session']['state']=='COMPLETED','Actual STOP command is acknowledged and completes the session')
        until(lambda:request('GET',raw,token),lambda rows:rows[0]['completeness']=='COMPLETE')
        check(True,'Final raw manifest marks the synthetic recording complete')
        report={'generated_at':datetime.now(timezone.utc).isoformat(),'checks_passed':len(CHECKS),'checks':CHECKS,'backend_jar_sha256':artifact['sha256'],'broker_version':'2.1.4','broker_archive_sha256':json.loads((ROOT/'tools/mosquitto-runtime.json').read_text())['archive']['sha256'],'actual_mosquitto_backend_postgresql_raw_dart_wss':True,'data':'synthetic simulator accounts/profiles/PPG only; no physical measurements','physical_sensor_tested':False,'clinical_accuracy_validated':False,'native_flutter_ui_built':False,'complete_system':False}
    finally:
        errors=[]
        if simulator:
            try:backend.stop_owned(simulator)
            except Exception:errors.append('own simulator shutdown')
        if account:
            for device in assigned:
                try:
                    until(lambda:request('GET','/api/devices',account['token']),lambda rows:all(d.get('device_id')!=device or d.get('connection_state')!='ONLINE' for d in rows),seconds=40) if simulator and device==assigned[0] else None
                    request('DELETE','/api/devices/'+device+'/assignment',account['token'],expected=204)
                except Exception:errors.append('fixture assignment cleanup')
            try:request('POST','/api/auth/logout',account['token'],expected=204)
            except Exception:errors.append('fixture logout')
        if enrolled:
            try:remove_credentials(enrolled)
            except Exception:errors.append('fixture MQTT account removal')
        if account:
            try:
                owner=str(uuid.UUID(account['id']))
                device_ids=','.join("'"+str(uuid.UUID(device))+"'::uuid" for device in assigned) or 'NULL::uuid'
                audit=database.sql(database.load(),"SELECT (SELECT count(*) FROM auth_sessions s WHERE s.user_id=u.user_id AND s.revoked_at IS NULL AND s.expires_at>now()),(SELECT count(*) FROM device_assignments a WHERE a.device_id IN ("+device_ids+") AND a.ended_at IS NULL),(SELECT count(*) FROM monitoring_sessions s JOIN device_assignments a ON a.assignment_id=s.assignment_id WHERE a.device_id IN ("+device_ids+") AND s.state='ACTIVE') FROM user_accounts u WHERE u.user_id='"+owner+"'::uuid AND u.email LIKE 'local-iot-%@example.test';",'family_health',app=True)
                if audit!='0|0|0' or any(device in mqtt.settings()['accounts'] for device in enrolled):raise RuntimeError('Synthetic fixture cleanup audit did not pass')
            except Exception:errors.append('fixture database/broker cleanup audit')
        for path in [*exports,*([stream] if stream else [])]:
            if path.exists():path.unlink()
        if errors:raise RuntimeError('IoT fixture cleanup failed: '+', '.join(errors))
    if report:
        report['cleanup_commands_succeeded']=True
        report['fixture_database_and_broker_cleanup_verified']=True
        if json.loads(backend.ARTIFACT.read_text(encoding='utf-8'))!=artifact:raise RuntimeError('Backend changed during the actual IoT workflow')
        (ROOT/'output/local-iot-workflow-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':
    try:main()
    except Exception as error:
        (PRIVATE/'iot-check-error.log').write_text(''.join(traceback.format_exception(error)),encoding='utf-8')
        if isinstance(error,subprocess.TimeoutExpired) and error.output:
            (PRIVATE/'iot-stream-error.log').write_bytes(error.output if isinstance(error.output,bytes) else error.output.encode())
        print(str(error) if isinstance(error,RuntimeError) else 'Actual IoT check failed; inspect private runtime logs.',file=sys.stderr);raise SystemExit(1)
