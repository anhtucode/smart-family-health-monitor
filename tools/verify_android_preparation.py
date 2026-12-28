"""Verify Android preparation and Gradle launch; do not claim an APK or installed SDK."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]

def require(value,message):
    if not value:raise RuntimeError(message)

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    gradle=json.loads((ROOT/'tools/gradle-runtime.json').read_text(encoding='utf-8'))
    wrapper=ROOT/'client/android/gradle/wrapper/gradle-wrapper.jar'
    require(digest(wrapper)==gradle['wrapper_jar_sha256'],'Gradle wrapper does not match its official checksum')
    properties=(wrapper.parent/'gradle-wrapper.properties').read_text(encoding='utf-8')
    require('distributionSha256Sum='+gradle['distribution_sha256'] in properties,'Gradle distribution checksum is not pinned')
    require('gradle-'+gradle['version']+'-bin.zip' in properties,'Unexpected Gradle distribution version')
    with (ROOT/'.runtime/android-gradle-version.log').open('wb') as log:
        result=subprocess.run(['powershell.exe','-NoProfile','-File',str(ROOT/'scripts/gradle.ps1'),'--version','--no-daemon'],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,timeout=120,creationflags=subprocess.CREATE_NO_WINDOW)
    text=(ROOT/'.runtime/android-gradle-version.log').read_text(encoding='utf-8',errors='replace')
    require(result.returncode==0 and 'Gradle '+gradle['version'] in text and re.search(r'Launcher JVM:\s+21\.',text),'Pinned Gradle did not launch on project JDK 21')
    snapshot=json.loads((ROOT/'.runtime/android-build-current.json').read_text(encoding='utf-8'))
    path=(ROOT/snapshot['path']).resolve()
    require(path.is_relative_to((ROOT/'.runtime/android-build').resolve()),'Build snapshot is outside project runtime')
    for name,expected in snapshot['source_files'].items():
        require(digest(ROOT/'client'/name)==expected and digest(path/name)==expected,'Android snapshot source is stale: '+name)
    for name,expected in snapshot['generated_files'].items():require(digest(path/name)==expected,'Generated build configuration changed: '+name)
    require(not (path/'windows').exists() and (ROOT/'client/windows').is_dir(),'Target isolation changed the original Windows project')
    config=json.loads((path/'.dart_tool/package_config.json').read_text(encoding='utf-8'))
    own=next(p for p in config['packages'] if p['name']=='family_health')
    require(own['rootUri']==path.as_uri()+'/','Build package points to a different app source tree')
    registry=json.loads((path/'.flutter-plugins-dependencies').read_text(encoding='utf-8'))
    plugins={p['name'] for p in registry['plugins']['android']}
    require({'file_selector_android','firebase_core','firebase_messaging'}.issubset(plugins),'Android plugin registry is missing file picker or FlutterFire')
    android='{http://schemas.android.com/apk/res/android}'
    manifest=ET.parse(path/'android/app/src/main/AndroidManifest.xml').getroot()
    settings={e.attrib[android+'name']:e.attrib.get(android+'value') for e in manifest.find('application').findall('meta-data')}
    require(settings.get('firebase_messaging_installation_id_enabled')=='true' and settings.get('firebase_messaging_auto_init_enabled')=='false','Android Push must use FIDs and start with auto-init disabled')
    require(any(e.attrib.get(android+'name')=='android.permission.POST_NOTIFICATIONS' for e in manifest.findall('uses-permission')),'Android notification permission is not declared')
    plan=json.loads((ROOT/'tools/android-sdk-plan.json').read_text(encoding='utf-8'))
    require(hashlib.sha256((ROOT/plan['license_copy']).read_text(encoding='utf-8').encode()).hexdigest()==plan['license_text_sha256'],'Prepared SDK license changed')
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'gradle_launch_verified':True,'gradle_version':gradle['version'],'jdk_major':21,'official_wrapper_and_distribution_checksums_pinned':True,'android_source_files_verified':len(snapshot['source_files']),'source_fingerprint':snapshot['source_fingerprint'],'original_windows_project_present':True,'windows_plugin_symlinks_required_for_this_snapshot':False,'sdk_installation_directory_exists':(ROOT/'.tools/android-sdk').exists(),'sdk_toolchain_verification_exists':(ROOT/'.tools/android-toolchain.json').exists(),'sdk_license_consent_record_exists':(ROOT/'.runtime/android-sdk-consent.json').exists(),'sdk_packages_in_plan':len(plan['packages']),'sdk_archive_bytes_in_plan':plan['total_archive_bytes'],'apk_build_verified':False,'native_ui_verified':False,'complete_system':False}
    report.update(android_plugins_verified=sorted(plugins),android_push_fid_source_prepared=True,
                  firebase_public_options_in_snapshot=snapshot.get('firebase_push_configured',False),actual_fcm_delivery_verified=False)
    (ROOT/'output/android-preparation-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print('Android preparation verified: Gradle/JDK launch and '+str(report['android_source_files_verified'])+' exact source files. SDK installation, APK and native UI are not verified.')

if __name__=='__main__':main()
