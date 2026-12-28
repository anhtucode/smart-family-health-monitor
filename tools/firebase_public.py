"""Prepare only public Firebase client options; never copy a service-account file."""
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

NATIVE_NAMES={'FIREBASE_APP_ID':'google_app_id','FIREBASE_API_KEY':'google_api_key',
              'FIREBASE_PROJECT_ID':'project_id','FIREBASE_MESSAGING_SENDER_ID':'gcm_defaultSenderId'}


def load_config(path):
    if path is None:return None
    content=Path(path).read_bytes()
    if len(content)>8192:raise RuntimeError('Firebase public options exceed the size limit')
    options=json.loads(content.decode('utf-8'))
    if not isinstance(options,dict) or set(options)!=set(NATIVE_NAMES):
        raise RuntimeError('Use exactly the four public FIREBASE_* client options, never a service-account/private-key file')
    patterns={'FIREBASE_APP_ID':r'1:[0-9]+:android:[a-fA-F0-9]{16,64}',
              'FIREBASE_API_KEY':r'AIza[A-Za-z0-9_-]{35}',
              'FIREBASE_PROJECT_ID':r'[a-z][a-z0-9-]{4,62}[a-z0-9]',
              'FIREBASE_MESSAGING_SENDER_ID':r'[0-9]{6,32}'}
    for name,pattern in patterns.items():
        if not isinstance(options[name],str) or not re.fullmatch(pattern,options[name]):raise RuntimeError('Invalid public Firebase client option: '+name)
    if options['FIREBASE_APP_ID'].split(':')[1]!=options['FIREBASE_MESSAGING_SENDER_ID']:raise RuntimeError('Firebase app ID and sender ID belong to different project numbers')
    return options


def fingerprint(options):
    return None if options is None else hashlib.sha256(json.dumps(options,sort_keys=True).encode()).hexdigest()


def write_config(destination,options):
    if options is None:return []
    destination=Path(destination)
    values=ET.Element('resources')
    for key,name in NATIVE_NAMES.items():ET.SubElement(values,'string',{'name':name,'translatable':'false'}).text=options[key]
    xml=destination/'android/app/src/main/res/values/firebase_push.xml';xml.parent.mkdir(parents=True,exist_ok=True)
    ET.ElementTree(values).write(xml,encoding='utf-8',xml_declaration=True)
    keep=destination/'android/app/src/main/res/raw/firebase_push_keep.xml';keep.parent.mkdir(parents=True,exist_ok=True)
    keep.write_text('<resources xmlns:tools="http://schemas.android.com/tools" tools:keep="'+','.join('@string/'+name for name in NATIVE_NAMES.values())+'" />\n',encoding='utf-8')
    definitions=destination/'firebase-dart-defines.json'
    definitions.write_text(json.dumps({'ENABLE_ANDROID_PUSH':'true',**options},indent=2)+'\n',encoding='utf-8')
    return [p.relative_to(destination).as_posix() for p in (xml,keep,definitions)]
