"""Manage this project's private loopback PostgreSQL cluster, never a system service."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.runtime/local-stack'
DATABASE=PRIVATE/'postgres'
DATA=DATABASE/'data'
CONFIG=PRIVATE/'database.json'
BIN=ROOT/'.tools/database/Library/bin'

def environment(config=None,app=False):
    env=dict(os.environ)
    env['PATH']=str(BIN)+os.pathsep+env.get('PATH','')
    # Do not inherit another Postgres installation's connection defaults.
    for key in ('PGHOST','PGPORT','PGDATABASE','PGUSER','PGPASSWORD','PGSERVICE','PGSERVICEFILE','PGPASSFILE','PGOPTIONS','PGSSLMODE'):
        env.pop(key,None)
    if config:
        env.update(PGHOST='127.0.0.1',PGPORT=str(config['port']),PGUSER='family_health' if app else 'postgres',PGPASSWORD=config['app_password'] if app else config['admin_password'],PGCONNECT_TIMEOUT='5',PGCLIENTENCODING='UTF8')
    return env

def load():
    config=json.loads(CONFIG.read_text(encoding='utf-8'))
    if set(config)!={'version','port','admin_password','app_password'} or config['version']!=1 or type(config['port']) is not int or not 1024<=config['port']<=65535:raise RuntimeError('Invalid private database configuration')
    if any(not re.fullmatch(r'[A-Za-z0-9_-]{43}',config[key]) for key in ('admin_password','app_password')):raise RuntimeError('Invalid database credential encoding')
    return config

def run(args,*,config=None,app=False,input=None,timeout=90,check=True):
    command=[str(BIN/args[0]),*map(str,args[1:])]
    options=dict(cwd=ROOT,env=environment(config,app),input=input,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',timeout=timeout,creationflags=subprocess.CREATE_NO_WINDOW)
    if args[0]=='pg_ctl.exe' and 'start' in args:
        # Windows server children can inherit a control process's pipe handle.
        # A file keeps communicate() from waiting for the long-lived server EOF.
        path=DATABASE/'startup-control.log'
        with path.open('w',encoding='utf-8') as log:result=subprocess.run(command,stdout=log,**options)
        result.stdout=path.read_text(encoding='utf-8',errors='replace')
    else:result=subprocess.run(command,stdout=subprocess.PIPE,**options)
    if check and result.returncode:
        with (DATABASE/'operations.log').open('a',encoding='utf-8') as log:log.write(result.stdout+'\n')
        raise RuntimeError('Database command failed; inspect private postgres/operations.log')
    return result

def sql(config,statement,database='postgres',app=False):
    return run(['psql.exe','-X','-q','-v','ON_ERROR_STOP=1','-A','-t','--dbname',database],config=config,app=app,input=statement+'\n').stdout.strip()

def running():
    return DATA.is_dir() and run(['pg_ctl.exe','-D',DATA,'status'],check=False,timeout=10).returncode==0

def start(config):
    if not (DATA/'PG_VERSION').is_file():raise RuntimeError('Initialize the local database first')
    if not running():run(['pg_ctl.exe','-D',DATA,'-l',DATABASE/'server.log','-w','-t','60','start'])
    actual=Path(sql(config,'SHOW data_directory;')).resolve()
    if actual!=DATA.resolve():raise RuntimeError('The port belongs to a different PostgreSQL cluster')

def initialize(port):
    DATABASE.mkdir(exist_ok=True)
    if CONFIG.is_file():
        config=load()
        if port and port!=config['port']:raise RuntimeError('Existing local cluster port differs; it was not changed')
    else:
        if DATA.exists() and any(DATA.iterdir()):raise RuntimeError('Unrecognized existing cluster; refusing to replace it')
        config={'version':1,'port':port or 55432,'admin_password':secrets.token_urlsafe(32),'app_password':secrets.token_urlsafe(32)}
        if not 1024<=config['port']<=65535:raise RuntimeError('Choose a port between 1024 and 65535')
        CONFIG.write_text(json.dumps(config,indent=2)+'\n',encoding='utf-8')
    if not (DATA/'PG_VERSION').is_file():
        if DATA.exists() and any(DATA.iterdir()):raise RuntimeError('Interrupted cluster initialization; inspect private logs before recovery')
        password=DATABASE/'init-password.txt';password.write_text(config['admin_password']+'\n',encoding='utf-8')
        try:
            run(['initdb.exe','-D',DATA,'--username=postgres','--pwfile='+str(password),'--encoding=UTF8','--locale=C','--auth-host=scram-sha-256','--auth-local=scram-sha-256','--no-instructions'])
        finally:password.unlink(missing_ok=True)
        with (DATA/'postgresql.conf').open('a',encoding='utf-8') as f:
            f.write("\n# Smart Family Health local-only development runtime\nlisten_addresses='127.0.0.1'\nport="+str(config['port'])+"\nmax_connections=40\nshared_buffers='64MB'\ntimezone='UTC'\npassword_encryption='scram-sha-256'\nlog_statement='none'\n")
    start(config)
    if sql(config,"SELECT 1 FROM pg_roles WHERE rolname='family_health';")!='1':
        # Secrets are sent over stdin, never included in command-line arguments.
        sql(config,"CREATE ROLE family_health LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '"+config['app_password']+"';")
    if sql(config,"SELECT 1 FROM pg_database WHERE datname='family_health';")!='1':sql(config,'CREATE DATABASE family_health OWNER family_health;')
    sql(config,'CREATE EXTENSION IF NOT EXISTS vector;','family_health')
    if sql(config,"SELECT extversion FROM pg_extension WHERE extname='vector';",'family_health',app=True)!='0.8.6':raise RuntimeError('pgvector runtime version differs from lock')
    result=sql(config,"SELECT ('[1,0,0]'::vector <=> '[1,0,0]'::vector)=0 AND ('[1,0,0]'::vector <=> '[0,1,0]'::vector)=1;",'family_health',app=True)
    if result!='t':raise RuntimeError('Actual pgvector cosine operator verification failed')
    return config

def status(config):
    if not running():return {'running':False,'port':config['port'],'windows_service_registered':False}
    start(config)
    version=sql(config,'SHOW server_version;')
    if not version.startswith('16.15'):raise RuntimeError('Unexpected PostgreSQL runtime version')
    vector=sql(config,"SELECT extversion FROM pg_extension WHERE extname='vector';",'family_health',app=True)
    app_superuser=sql(config,"SELECT rolsuper FROM pg_roles WHERE rolname=current_user;",'family_health',app=True)
    listen=sql(config,'SHOW listen_addresses;')
    migrated=sql(config,"SELECT to_regclass('public.flyway_schema_history') IS NOT NULL;",'family_health',app=True)=='t'
    migrations=[]
    if migrated:migrations=sql(config,'SELECT version FROM flyway_schema_history WHERE success AND version IS NOT NULL ORDER BY installed_rank;','family_health',app=True).splitlines()
    cosine=sql(config,"SELECT ('[1,0,0]'::vector <=> '[1,0,0]'::vector)=0 AND ('[1,0,0]'::vector <=> '[0,1,0]'::vector)=1;",'family_health',app=True)=='t'
    return {'generated_at':datetime.now(timezone.utc).isoformat(),'running':True,'postgresql':version,'pgvector':vector,'port':config['port'],'listen_addresses':listen,'application_role_superuser':app_superuser=='t','successful_flyway_versions':migrations,'actual_cosine_operator_verified':cosine,'windows_service_registered':False,'complete_system':False}

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['init','start','status','stop']);parser.add_argument('--port',type=int,default=0);args=parser.parse_args()
    if not PRIVATE.is_dir():raise RuntimeError('Use scripts/database.ps1 to create/verify the private runtime directory')
    if not (BIN/'postgres.exe').is_file():raise RuntimeError('Run tools/bootstrap_database.py first')
    config=initialize(args.port) if args.action=='init' else load()
    if args.action=='start':start(config)
    if args.action=='stop' and running():run(['pg_ctl.exe','-D',DATA,'-m','fast','-w','-t','60','stop'])
    report=status(config)
    (ROOT/'output/database-runtime-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    try:main()
    except Exception as error:
        # RuntimeError messages are deliberately credential-free. Native command
        # output is kept only inside the ACL-protected runtime directory.
        print(str(error) if isinstance(error,RuntimeError) else 'Local database operation failed; inspect the private runtime directory.',file=sys.stderr)
        raise SystemExit(1)
