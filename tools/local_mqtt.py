"""Private loopback Mosquitto controller; no installer, Windows service or public listener."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import struct
import subprocess
import sys
import time
import uuid
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12
import local_backend as backend

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.runtime/local-stack'
FOLDER=PRIVATE/'mqtt'
BIN=ROOT/'.tools/mosquitto'
PID=FOLDER/'process.json'
CONFIG=FOLDER/'credentials.json'
PORT=18883

def environment():
    env=dict(os.environ)
    env['PATH']=str(BIN)+os.pathsep+str(ROOT/'.tools/database/Library/bin')+os.pathsep+env.get('PATH','')
    return env

def verify_binary():
    manifest=BIN/'verified-files.json'
    if not manifest.is_file():raise RuntimeError('Run tools/bootstrap_mosquitto.py first')
    installed=json.loads(manifest.read_text(encoding='utf-8'))
    spec=json.loads((ROOT/'tools/mosquitto-runtime.json').read_text(encoding='utf-8'))
    files=installed['files']
    if installed.get('archive_sha256')!=spec['archive']['sha256'] or set(files)!=set(spec['files']):raise RuntimeError('Mosquitto runtime manifest differs from its pinned package')
    for name,digest in files.items():
        path=BIN/name
        if path.parent!=BIN or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:raise RuntimeError('Mosquitto runtime file differs from the verified package')
    if not all(name in files for name in ('mosquitto.exe','mosquitto_passwd.exe','mosquitto_signal.exe')):raise RuntimeError('Incomplete Mosquitto binary manifest')

def settings():
    FOLDER.mkdir(exist_ok=True)
    if not CONFIG.is_file():
        CONFIG.write_text(json.dumps({'version':1,'accounts':{'backend-service':secrets.token_urlsafe(32),'health-probe':secrets.token_urlsafe(32)}},indent=2)+'\n',encoding='utf-8')
    config=json.loads(CONFIG.read_text(encoding='utf-8'))
    if set(config)!={'version','accounts'} or config['version']!=1 or not {'backend-service','health-probe'}<=config['accounts'].keys():raise RuntimeError('Invalid private MQTT configuration')
    for name,password in config['accounts'].items():
        if name not in {'backend-service','health-probe'}:
            if str(uuid.UUID(name))!=name:raise RuntimeError('Device MQTT username must be its canonical UUID')
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',password):raise RuntimeError('Unexpected private MQTT credential encoding')
    return config

def current():
    if not PID.is_file():return None
    record=json.loads(PID.read_text(encoding='utf-8'))
    if Path(record['executable']).resolve()!=(BIN/'mosquitto.exe').resolve():raise RuntimeError('Broker PID file does not refer to this project executable')
    return record if backend.identity(record['pid'])==record else None

def run(arguments):
    result=subprocess.run([str(BIN/arguments[0]),*arguments[1:]],cwd=FOLDER,env=environment(),stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW,timeout=30)
    if result.returncode:
        (FOLDER/'control-error.log').write_bytes(result.stdout)
        raise RuntimeError('Mosquitto control failed; inspect private mqtt/control-error.log')

def mqtt_connect(username,password,*,context=None):
    context=context or ssl.create_default_context(cafile=str(backend.CA))
    connection=context.wrap_socket(socket.create_connection(('127.0.0.1',PORT),timeout=4),server_hostname='localhost')
    def text(value):
        data=value.encode('utf-8');return struct.pack('!H',len(data))+data
    payload=b'\x00\x04MQTT\x04\xc2\x00\x0a'+text('fh-local-probe')+text(username)+text(password)
    length=len(payload);encoded=bytearray()
    while True:
        digit=length%128;length//=128;encoded.append(digit|(128 if length else 0))
        if not length:break
    try:
        connection.sendall(b'\x10'+bytes(encoded)+payload)
        response=bytearray()
        while len(response)<4:
            data=connection.recv(4-len(response))
            if not data:raise RuntimeError('MQTT closed before CONNACK')
            response.extend(data)
        if response[:3]!=b'\x20\x02\x00' or response[3]!=0:raise RuntimeError('MQTT authentication rejected')
        return connection
    except BaseException:
        connection.close();raise

def health(config):
    try:
        connection=mqtt_connect('health-probe',config['accounts']['health-probe'])
        connection.sendall(b'\xe0\x00');connection.close();return True
    except (OSError,RuntimeError):return False

def prepare(config):
    services=backend.settings();backend.certificates(services)
    key,leaf,chain=pkcs12.load_key_and_certificates((backend.TLS/'server.p12').read_bytes(),services['tls_password'].encode())
    (FOLDER/'server-key.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    (FOLDER/'server-chain.pem').write_bytes(leaf.public_bytes(serialization.Encoding.PEM)+b''.join(c.public_bytes(serialization.Encoding.PEM) for c in chain or []))
    temporary=FOLDER/('passwords-'+uuid.uuid4().hex+'.tmp')
    try:
        temporary.write_text(''.join(name+':'+password+'\n' for name,password in config['accounts'].items()),encoding='ascii')
        run(['mosquitto_passwd.exe','-U',str(temporary)])
        temporary.replace(FOLDER/'passwords')
    finally:
        if temporary.exists():temporary.unlink()
    (FOLDER/'acl.conf').write_bytes((ROOT/'infrastructure/mqtt/acl.conf').read_bytes())
    data=FOLDER/'data';data.mkdir(exist_ok=True)
    path=lambda name:(FOLDER/name).resolve().as_posix()
    text=f'''listener {PORT} 127.0.0.1
protocol mqtt
allow_anonymous false
use_username_as_clientid true
password_file {path('passwords')}
acl_file {path('acl.conf')}
certfile {path('server-chain.pem')}
keyfile {path('server-key.pem')}
tls_version tlsv1.2
max_packet_size 262144
max_inflight_messages 20
persistence true
persistence_location {data.resolve().as_posix()}/
log_type error
log_type warning
'''
    (FOLDER/'mosquitto.conf').write_text(text,encoding='utf-8')

def start():
    verify_binary();config=settings()
    if current():
        if not health(config):raise RuntimeError('Project broker is alive but TLS/authentication is not ready; inspect private mqtt/broker.log')
        return
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1',PORT))==0:raise RuntimeError('Port 18883 belongs to another process; it was not adopted or stopped')
    prepare(config)
    with (FOLDER/'broker.log').open('ab') as log:
        child=subprocess.Popen([str(BIN/'mosquitto.exe'),'-c',str(FOLDER/'mosquitto.conf')],cwd=FOLDER,env=environment(),stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    record=backend.identity(child.pid)
    if not record:raise RuntimeError('Mosquitto exited at launch; inspect private mqtt/broker.log')
    PID.write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    deadline=time.monotonic()+30
    while time.monotonic()<deadline:
        if child.poll() is not None:raise RuntimeError('Mosquitto exited; inspect private mqtt/broker.log')
        if health(config):
            services=backend.settings();services['mqtt_enabled']=True
            backend.CONFIG.write_text(json.dumps(services,indent=2)+'\n',encoding='utf-8')
            return
        time.sleep(.5)
    raise RuntimeError('Mosquitto readiness deadline exceeded; own process retained for inspection')

def stop():
    record=current()
    if not record:return
    verify_binary()
    run(['mosquitto_signal.exe','-p',str(record['pid']),'shutdown'])
    deadline=time.monotonic()+20
    while time.monotonic()<deadline:
        if backend.identity(record['pid'])!=record:return
        time.sleep(.2)
    raise RuntimeError('Project broker did not shut down cleanly; no process was force-killed')

def enroll(path):
    path=path.resolve()
    if not path.is_relative_to(PRIVATE.resolve()) or not path.is_file():raise RuntimeError('Local enrollment must be a file inside the private stack directory')
    export=json.loads(path.read_text(encoding='utf-8'));device=str(uuid.UUID(export['device_id']))
    config=settings();password=export['mqtt_password']
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}',password):raise RuntimeError('Unexpected provisioned credential encoding')
    if device in config['accounts'] and config['accounts'][device]!=password:raise RuntimeError('An existing broker credential would change; rotate explicitly')
    config['accounts'][device]=password
    CONFIG.write_text(json.dumps(config,indent=2)+'\n',encoding='utf-8')
    verify_binary();prepare(config)
    record=current()
    if record:run(['mosquitto_signal.exe','-p',str(record['pid']),'config-reload'])
    print('Provisioned device credential added to this private broker; no credential printed.')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['start','stop','status','enroll']);parser.add_argument('--enrollment',type=Path);args=parser.parse_args()
    if not PRIVATE.is_dir():raise RuntimeError('Use scripts/mqtt.ps1 to verify private directory permissions')
    if args.action=='start':start()
    if args.action=='stop':stop()
    if args.action=='enroll':
        if not args.enrollment:raise RuntimeError('Provide --enrollment for your private device export')
        enroll(args.enrollment)
    record=current();config=settings() if CONFIG.is_file() else None
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'running':bool(record),'tls_and_authentication_ready':bool(record and config and health(config)),'uri':'ssl://localhost:'+str(PORT),'bind_address':'127.0.0.1','windows_service_registered':False,'actual_device_workflow_verified':False,'physical_sensor_tested':False,'complete_system':False}
    (ROOT/'output/local-mqtt-runtime-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(json.dumps(report,indent=2))

if __name__=='__main__':
    try:main()
    except Exception as error:
        print(str(error) if isinstance(error,RuntimeError) else 'Local MQTT operation failed; inspect private mqtt logs.',file=sys.stderr);raise SystemExit(1)
