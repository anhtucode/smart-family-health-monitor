"""Exercise optional public Firebase config and prove default builds do not reuse it."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from test_firebase_public import OPTIONS

ROOT=Path(__file__).resolve().parents[1]


def require(value,message):
    if not value:raise RuntimeError(message)


def prepare(*args):
    result=subprocess.run([sys.executable,str(ROOT/'tools/prepare_android_build.py'),*args],cwd=ROOT,capture_output=True,text=True,encoding='utf-8',timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
    require(result.returncode==0,'Android source preparation failed')
    state=json.loads((ROOT/'.runtime/android-build-current.json').read_text(encoding='utf-8'))
    path=(ROOT/state['path']).resolve()
    require(path.is_relative_to((ROOT/'.runtime/android-build').resolve()),'Snapshot escaped the project runtime')
    return state,path


def main():
    fixture=ROOT/'.runtime'/('firebase-public-fixture-'+uuid.uuid4().hex+'.json')
    with fixture.open('x',encoding='utf-8') as stream:json.dump(OPTIONS,stream)
    try:
        configured,path=prepare('--firebase-config',str(fixture))
        require(configured['firebase_push_configured'],'Public Firebase configuration was not applied')
        native={e.attrib['name']:e.text for e in ET.parse(path/'android/app/src/main/res/values/firebase_push.xml').getroot()}
        definitions=json.loads((path/'firebase-dart-defines.json').read_text(encoding='utf-8'))
        require(native['google_app_id']==definitions['FIREBASE_APP_ID']==OPTIONS['FIREBASE_APP_ID'],'Native and Dart Firebase app IDs differ')
        require(definitions['ENABLE_ANDROID_PUSH']=='true','Configured Android Push was not enabled for the build')
    finally:
        fixture.unlink(missing_ok=True)
        disabled,clean=prepare()
    require(not disabled['firebase_push_configured'] and disabled['firebase_public_options_sha256'] is None,'Default build reused a Firebase configuration')
    require(not (clean/'firebase-dart-defines.json').exists() and not (clean/'android/app/src/main/res/values/firebase_push.xml').exists(),'Synthetic Firebase config leaked into the default build')
    result=subprocess.run([sys.executable,str(ROOT/'tools/test_firebase_public.py')],cwd=ROOT,capture_output=True,text=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
    require(result.returncode==0 and 'Ran 4 tests' in result.stderr,'Public Firebase configuration tests failed')
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'public_config_tests_passed':4,'same_native_and_dart_public_options_verified':True,'service_account_and_unknown_keys_rejected':True,'configured_and_unconfigured_snapshots_isolated':True,'default_snapshot_push_configured':False,'source_files_verified':len(disabled['source_files']),'fixture_type':'synthetic public Firebase options only; no Firebase requests','sdk_installed_verified':False,'apk_built_verified':False,'actual_fcm_delivery_verified':False,'complete_system':False}
    (ROOT/'output/android-push-preparation-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print('Public Firebase configuration verified: four tests, matching native/Dart options and clean unconfigured default snapshot. No SDK, APK or real Push verified.')


if __name__=='__main__':main()
