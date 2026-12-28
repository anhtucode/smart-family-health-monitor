"""Run this project's packaged Backend on loopback HTTPS with its actual vector database."""
from __future__ import annotations
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timedelta, timezone
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import subprocess
import sys
import time
import uuid
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
import local_database

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.runtime/local-stack'
CONFIG=PRIVATE/'services.json'
PID=PRIVATE/'backend-process.json'
ARTIFACT=PRIVATE/'backend-artifact.json'
JAR=ROOT/'backend/target/backend-0.1.0-SNAPSHOT.jar'
TLS=PRIVATE/'tls'
CA=TLS/'ca.pem'
kernel=ctypes.WinDLL('kernel32',use_last_error=True)
kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle.restype=wintypes.BOOL
kernel.QueryFullProcessImageNameW.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)];kernel.QueryFullProcessImageNameW.restype=wintypes.BOOL
kernel.GetProcessTimes.argtypes=[wintypes.HANDLE,*([ctypes.POINTER(wintypes.FILETIME)]*4)];kernel.GetProcessTimes.restype=wintypes.BOOL
kernel.GetExitCodeProcess.argtypes=[wintypes.HANDLE,ctypes.POINTER(wintypes.DWORD)];kernel.GetExitCodeProcess.restype=wintypes.BOOL
kernel.TerminateProcess.argtypes=[wintypes.HANDLE,wintypes.UINT];kernel.TerminateProcess.restype=wintypes.BOOL
kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];kernel.WaitForSingleObject.restype=wintypes.DWORD

def identity_handle(handle,pid):
    code=wintypes.DWORD();size=wintypes.DWORD(4096);name=ctypes.create_unicode_buffer(size.value)
    created,exited,kern,user=(wintypes.FILETIME() for _ in range(4))
    if not kernel.GetExitCodeProcess(handle,ctypes.byref(code)) or code.value!=259:return None
    if not kernel.QueryFullProcessImageNameW(handle,0,name,ctypes.byref(size)) or not kernel.GetProcessTimes(handle,ctypes.byref(created),ctypes.byref(exited),ctypes.byref(kern),ctypes.byref(user)):return None
    return {'pid':pid,'executable':str(Path(name.value).resolve()),'created_ticks':created.dwHighDateTime<<32|created.dwLowDateTime}

def identity(pid):
    handle=kernel.OpenProcess(0x1000,False,pid)
    if not handle:return None
    try:return identity_handle(handle,pid)
    finally:kernel.CloseHandle(handle)

class ProcessEntry(ctypes.Structure):
    _fields_=[('dwSize',wintypes.DWORD),('cntUsage',wintypes.DWORD),('th32ProcessID',wintypes.DWORD),('th32DefaultHeapID',ctypes.c_size_t),('th32ModuleID',wintypes.DWORD),('cntThreads',wintypes.DWORD),('th32ParentProcessID',wintypes.DWORD),('pcPriClassBase',wintypes.LONG),('dwFlags',wintypes.DWORD),('szExeFile',wintypes.WCHAR*260)]

def descendants(root):
    if identity(root['pid'])!=root:return []
    kernel.CreateToolhelp32Snapshot.argtypes=[wintypes.DWORD,wintypes.DWORD];kernel.CreateToolhelp32Snapshot.restype=wintypes.HANDLE
    kernel.Process32FirstW.argtypes=[wintypes.HANDLE,ctypes.POINTER(ProcessEntry)];kernel.Process32FirstW.restype=wintypes.BOOL
    kernel.Process32NextW.argtypes=[wintypes.HANDLE,ctypes.POINTER(ProcessEntry)];kernel.Process32NextW.restype=wintypes.BOOL
    snapshot=kernel.CreateToolhelp32Snapshot(2,0)
    if not snapshot or snapshot==ctypes.c_void_p(-1).value:raise RuntimeError('Cannot inspect owned process descendants')
    parents={};entry=ProcessEntry();entry.dwSize=ctypes.sizeof(entry)
    try:
        more=kernel.Process32FirstW(snapshot,ctypes.byref(entry))
        while more:
            parents[entry.th32ProcessID]=entry.th32ParentProcessID
            more=kernel.Process32NextW(snapshot,ctypes.byref(entry))
    finally:kernel.CloseHandle(snapshot)
    found={root['pid']};records=[]
    for _ in range(16):
        added=False
        for pid,parent in parents.items():
            if pid not in found and parent in found:
                value=identity(pid)
                if value and value['created_ticks']>=root['created_ticks']:
                    found.add(pid);records.append(value);added=True
        if not added:break
    return sorted(records,key=lambda value:value['created_ticks'],reverse=True)

def stop_owned(record):
    handle=kernel.OpenProcess(0x1000|0x0001|0x100000,False,record['pid'])
    if not handle:return
    try:
        if identity_handle(handle,record['pid'])!=record:raise RuntimeError('Process identity changed; refusing to stop it')
        if not kernel.TerminateProcess(handle,0):raise RuntimeError('Could not stop owned Backend process')
        kernel.WaitForSingleObject(handle,10000)
    finally:kernel.CloseHandle(handle)

def settings():
    if CONFIG.exists():
        config=json.loads(CONFIG.read_text(encoding='utf-8'))
        if config.get('version')!=1 or not all(isinstance(config.get(key),str) and len(config[key])>=32 for key in ('tls_password','ai_service_key')):raise RuntimeError('Invalid private service configuration')
        return config
    config={'version':1,'tls_password':secrets.token_urlsafe(32),'ai_service_key':secrets.token_urlsafe(48),'ai_enabled':False,'chat_model':'','embedding_model':'','embedding_model_id':'','embedding_dimensions':0}
    CONFIG.write_text(json.dumps(config,indent=2)+'\n',encoding='utf-8');return config

def certificates(config):
    TLS.mkdir(exist_ok=True)
    if (TLS/'server.p12').is_file() and CA.is_file():
        cert=x509.load_pem_x509_certificate(CA.read_bytes())
        if cert.not_valid_after_utc<=datetime.now(timezone.utc):raise RuntimeError('Local CA expired; renew explicitly before starting Backend')
    else:
        if any(TLS.iterdir()):raise RuntimeError('Partial TLS setup found; inspect private files before replacing certificates')
        now=datetime.now(timezone.utc);key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Smart Family Health Local Development CA')])
        ca=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=365)).add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True).add_extension(x509.KeyUsage(digital_signature=True,key_encipherment=False,content_commitment=False,data_encipherment=False,key_agreement=False,key_cert_sign=True,crl_sign=True,encipher_only=None,decipher_only=None),critical=True).add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()),critical=False).add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()),critical=False).sign(key,hashes.SHA256()))
        leaf_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        leaf=(x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'localhost')])).issuer_name(name).public_key(leaf_key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(minutes=5)).not_valid_after(now+timedelta(days=90)).add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True).add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost'),x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]),critical=False).add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False).add_extension(x509.KeyUsage(digital_signature=True,key_encipherment=True,content_commitment=False,data_encipherment=False,key_agreement=False,key_cert_sign=False,crl_sign=False,encipher_only=None,decipher_only=None),critical=True).add_extension(x509.SubjectKeyIdentifier.from_public_key(leaf_key.public_key()),critical=False).add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()),critical=False).sign(key,hashes.SHA256()))
        CA.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
        (TLS/'ca-key.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.BestAvailableEncryption(config['tls_password'].encode())))
        (TLS/'server.p12').write_bytes(pkcs12.serialize_key_and_certificates(b'family-health',leaf_key,leaf,[ca],serialization.BestAvailableEncryption(config['tls_password'].encode())))
    public=CA.read_bytes()
    (ROOT/'output/local-ca.pem').write_bytes(public)
    # Existing assets/ is already declared in pubspec.yaml. This public, machine-
    # specific CA is generated and ignored, not trusted in Windows globally.
    (ROOT/'client/assets/local-ca.pem').write_bytes(public)

def health():
    connection=http.client.HTTPSConnection('localhost',8443,context=ssl.create_default_context(cafile=str(CA)),timeout=4)
    try:
        connection.request('GET','/actuator/health');response=connection.getresponse();body=response.read(8193)
        return response.status==200 and len(body)<=8192 and json.loads(body).get('status')=='UP'
    except (OSError,ValueError):return False
    finally:connection.close()

def record():
    if not PID.is_file():return None
    value=json.loads(PID.read_text(encoding='utf-8'))
    return value if identity(value['pid'])==value else None

def start():
    config=settings();certificates(config)
    database=local_database.load();local_database.start(database)
    if record():return
    if not JAR.is_file():raise RuntimeError('Build Backend with Maven verify first')
    sources=[p for p in (ROOT/'backend/src/main').rglob('*') if p.is_file()]+[ROOT/'backend/pom.xml']
    if max(p.stat().st_mtime_ns for p in sources)>JAR.stat().st_mtime_ns:raise RuntimeError('Packaged Backend is older than source; run Maven verify first')
    tools=json.loads((ROOT/'.tools/toolchain.json').read_text(encoding='utf-8'));java=Path(tools['java_home'])/'bin/java.exe'
    jar_bytes=JAR.read_bytes();jar_hash=hashlib.sha256(jar_bytes).hexdigest()
    artifacts=PRIVATE/'artifacts';artifacts.mkdir(exist_ok=True)
    snapshot=artifacts/(jar_hash+'.jar')
    if not snapshot.is_file():snapshot.write_bytes(jar_bytes)
    if hashlib.sha256(snapshot.read_bytes()).hexdigest()!=jar_hash:raise RuntimeError('Backend artifact snapshot hash mismatch')
    env=dict(os.environ,DATABASE_URL='jdbc:postgresql://127.0.0.1:'+str(database['port'])+'/family_health',DATABASE_USER='family_health',DATABASE_PASSWORD=database['app_password'],SERVER_ADDRESS='127.0.0.1',PORT='8443',SERVER_SSL_ENABLED='true',SERVER_SSL_KEY_STORE_TYPE='PKCS12',SERVER_SSL_KEY_STORE='file:'+str((TLS/'server.p12').resolve()).replace('\\','/'),SERVER_SSL_KEY_STORE_PASSWORD=config['tls_password'],RAW_STORAGE_ROOT=str(PRIVATE/'raw'),KNOWLEDGE_STORAGE_ROOT=str(PRIVATE/'knowledge'),AI_ENABLED=str(config['ai_enabled']).lower(),AI_ORIGIN='http://127.0.0.1:8090',AI_SERVICE_KEY=config['ai_service_key'],AI_EMBEDDING_MODEL_ID=config['embedding_model_id'],AI_EMBEDDING_DIMENSIONS=str(config['embedding_dimensions']),MQTT_ENABLED='false',FCM_ENABLED='false',WNS_ENABLED='false')
    mqtt_enabled=config.get('mqtt_enabled',False)
    if type(mqtt_enabled) is not bool:raise RuntimeError('Invalid private MQTT enable flag')
    if mqtt_enabled:
        mqtt=json.loads((PRIVATE/'mqtt/credentials.json').read_text(encoding='utf-8'))
        password=mqtt.get('accounts',{}).get('backend-service','')
        if not re.fullmatch(r'[A-Za-z0-9_-]{43}',password):raise RuntimeError('Invalid private Backend MQTT credential')
        env.update(MQTT_ENABLED='true',MQTT_URI='ssl://localhost:18883',MQTT_USERNAME='backend-service',MQTT_PASSWORD=password,MQTT_CA_FILE=str(CA))
    # Every secret is in the child environment; args contain no credentials.
    with (PRIVATE/'backend.log').open('ab') as log:
        child=subprocess.Popen([str(java),'-Xms96m','-Xmx384m','-jar',str(snapshot)],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    own=identity(child.pid)
    if not own:raise RuntimeError('Backend process exited during startup; inspect private backend.log')
    PID.write_text(json.dumps(own,indent=2)+'\n',encoding='utf-8')
    ARTIFACT.write_text(json.dumps({'process':own,'path':str(snapshot.relative_to(ROOT)),'sha256':jar_hash,'ai_enabled':config['ai_enabled'],'mqtt_enabled':mqtt_enabled,'embedding_model_id':config['embedding_model_id']},indent=2)+'\n',encoding='utf-8')
    deadline=time.monotonic()+90
    while time.monotonic()<deadline:
        if child.poll() is not None:raise RuntimeError('Backend exited; inspect private backend.log')
        if health():return
        time.sleep(1)
    raise RuntimeError('Backend readiness deadline exceeded; process was retained for inspection')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['start','restart','status','stop','renew-tls']);args=parser.parse_args()
    if not PRIVATE.is_dir():raise RuntimeError('Use scripts/backend.ps1 to verify private runtime permissions')
    if args.action=='restart':
        previous=record()
        if previous:stop_owned(previous)
    if args.action in {'start','restart'}:start()
    own=record()
    if args.action=='stop' and own:stop_owned(own);own=record()
    if args.action=='renew-tls':
        if own:raise RuntimeError('Stop this project Backend before renewing its development TLS certificates')
        if TLS.exists():
            backup=PRIVATE/('tls-backup-'+str(uuid.uuid4()))
            if TLS.resolve().parent!=PRIVATE.resolve() or backup.resolve().parent!=PRIVATE.resolve() or backup.exists():raise RuntimeError('TLS backup paths must stay in the private project runtime')
            TLS.rename(backup)
        certificates(settings())
    up=bool(own) and health()
    artifact=json.loads(ARTIFACT.read_text(encoding='utf-8')) if ARTIFACT.is_file() else {}
    bound=own is not None and artifact.get('process')==own
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'running':bool(own),'https_health_up':up,'url':'https://localhost:8443','ca_file':'output/local-ca.pem','ca_sha256':hashlib.sha256(CA.read_bytes()).hexdigest() if CA.is_file() else None,'jar_sha256':artifact.get('sha256') if bound else hashlib.sha256(JAR.read_bytes()).hexdigest() if JAR.is_file() else None,'ai_enabled':artifact.get('ai_enabled') if bound else None,'windows_service_registered':False,'complete_system':False}
    if up:report['database']=local_database.status(local_database.load())
    (ROOT/'output/local-backend-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    try:main()
    except Exception as error:
        print(str(error) if isinstance(error,RuntimeError) else 'Local Backend operation failed; inspect private runtime logs.',file=sys.stderr)
        raise SystemExit(1)
