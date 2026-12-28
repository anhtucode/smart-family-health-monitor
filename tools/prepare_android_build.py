"""Snapshot the complete shared app and Android platform without touching the Windows project."""
from datetime import datetime, timezone
import argparse
import hashlib
import json
from pathlib import Path
import shutil
from urllib.parse import urljoin
import uuid
import firebase_public
import android_profile

ROOT=Path(__file__).resolve().parents[1]
CLIENT=ROOT/'client'
PARENT=ROOT/'.runtime/android-build'
POINTER=ROOT/'.runtime/android-build-current.json'

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def sources():
    files=[]
    for name in ('lib','assets','android'):
        for path in (CLIENT/name).rglob('*'):
            if not path.is_file():continue
            relative=path.relative_to(CLIENT)
            if any(part in {'.gradle','.cxx','build'} for part in relative.parts):continue
            if path.name in {'local.properties','key.properties'} or path.suffix.lower() in {'.jks','.keystore'}:continue
            files.append(path)
    files.extend(CLIENT/name for name in ('pubspec.yaml','pubspec.lock','analysis_options.yaml'))
    return sorted(files)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--firebase-config',type=Path)
    options=firebase_public.load_config(parser.parse_args().firebase_config)
    firebase_hash=firebase_public.fingerprint(options)
    files=sources()
    for path in files:
        if not path.resolve().is_relative_to(CLIENT.resolve()):raise RuntimeError('Unexpected source path outside the client')
    hashes={p.relative_to(CLIENT).as_posix():digest(p) for p in files}
    fingerprint=hashlib.sha256('\n'.join(name+':'+value for name,value in hashes.items()).encode()).hexdigest()
    sdk=json.loads((ROOT/'.tools/flutter-toolchain.json').read_text(encoding='utf-8'))
    config_path=CLIENT/'.dart_tool/package_config.json'
    graph_path=CLIENT/'.dart_tool/package_graph.json'
    if not graph_path.is_file():raise RuntimeError('Run pub get for the shared app before preparing Android')
    graph_hash=digest(graph_path)
    plugins=CLIENT/'.flutter-plugins-dependencies'
    config_hash=digest(config_path)
    plugins_hash=digest(plugins) if plugins.is_file() else None
    if POINTER.is_file():
        previous=json.loads(POINTER.read_text(encoding='utf-8'))
        previous_path=(ROOT/previous['path']).resolve()
        if not previous_path.is_relative_to(PARENT.resolve()):raise RuntimeError('Build pointer escaped project runtime')
        if previous.get('source_fingerprint')==fingerprint and previous.get('flutter_revision')==sdk['revision'] and previous.get('flutter_sdk_path')==sdk['sdk'] and previous.get('package_config_sha256')==config_hash and previous.get('package_graph_sha256')==graph_hash and previous.get('plugin_registry_sha256')==plugins_hash and previous.get('firebase_public_options_sha256')==firebase_hash:
            checked={**hashes,**previous.get('generated_files',{})}
            checked.pop('android/local.properties',None)
            try:
                android_profile.local_properties(previous_path/'android/local.properties',ROOT/'.tools/android-sdk',sdk['sdk'])
                valid_properties=True
            except (OSError,ValueError):valid_properties=False
            if valid_properties and all((previous_path/name).is_file() and digest(previous_path/name)==expected for name,expected in checked.items()):
                print('Existing Android build snapshot matches the complete shared app sources.');return
    PARENT.mkdir(exist_ok=True)
    destination=PARENT/('client-'+uuid.uuid4().hex[:12])
    if destination.resolve().parent!=PARENT.resolve() or destination.exists():raise RuntimeError('Build snapshot must be a new project runtime directory')
    destination.mkdir()
    for path in files:
        output=destination/path.relative_to(CLIENT)
        output.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,output)
    config=json.loads(config_path.read_text(encoding='utf-8'))
    for package in config['packages']:
        package['rootUri']=(destination.as_uri()+'/') if package['name']=='family_health' else urljoin(config_path.parent.as_uri()+'/',package['rootUri'])
    dart_tool=destination/'.dart_tool';dart_tool.mkdir()
    (dart_tool/'package_config.json').write_text(json.dumps(config,indent=2)+'\n',encoding='utf-8')
    shutil.copyfile(graph_path,dart_tool/'package_graph.json')
    if plugins.is_file():shutil.copyfile(plugins,destination/plugins.name)
    path_value=lambda p:str(p.resolve()).replace('\\','/')
    (destination/'android/local.properties').write_text('flutter.sdk='+path_value(Path(sdk['sdk']))+'\nsdk.dir='+path_value(ROOT/'.tools/android-sdk')+'\n',encoding='utf-8')
    if (destination/'windows').exists() or not (CLIENT/'windows').is_dir():raise RuntimeError('Android snapshot must leave the original Windows platform intact')
    if any(digest(destination/name)!=expected for name,expected in hashes.items()):raise RuntimeError('Build snapshot does not exactly match application sources')
    generated={name:digest(destination/name) for name in ('.dart_tool/package_config.json','.dart_tool/package_graph.json','android/local.properties')}
    for name in firebase_public.write_config(destination,options):generated[name]=digest(destination/name)
    if plugins.is_file():generated[plugins.name]=digest(destination/plugins.name)
    record={'prepared_at':datetime.now(timezone.utc).isoformat(),'path':destination.relative_to(ROOT).as_posix(),'source_fingerprint':fingerprint,'flutter_revision':sdk['revision'],'flutter_sdk_path':sdk['sdk'],'package_config_sha256':config_hash,'plugin_registry_sha256':plugins_hash,'source_files':hashes,'generated_files':generated,'complete_shared_app_copied':True,'original_windows_project_preserved':True,'sdk_installed_verified':False,'apk_built':False,'native_ui_tested':False}
    record.update(firebase_push_configured=options is not None,firebase_public_options_sha256=firebase_hash)
    record['package_graph_sha256']=graph_hash
    (destination/'source-snapshot.json').write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    POINTER.write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    (ROOT/'output/android-build-preparation.json').write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    print('Prepared '+str(len(files))+' exact source files for Android; shared app features and original Windows project preserved. No APK built.')

if __name__=='__main__':main()
