"""Prepare an inspectable SDK package plan from official metadata, without accepting licenses."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import urllib.request
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
URL='https://dl.google.com/android/repository/repository2-1.xml'
SELECTION={
    'cmdline-tools;24.0':'commandlinetools-win-17093898_latest.zip',
    'platforms;android-36':'platform-36_r02.zip',
    'build-tools;36.0.0':'build-tools_r36_windows.zip',
    'platform-tools':'platform-tools_r37.0.3-win.zip',
    'ndk;28.2.13676358':'android-ndk-r28c-windows.zip',
}

def main():
    request=urllib.request.Request(URL,headers={'User-Agent':'SmartFamilyHealth-Bootstrap/1'})
    data=urllib.request.urlopen(request,timeout=30).read(8000001)
    if len(data)>8000000:raise RuntimeError('Unexpected SDK metadata size')
    (ROOT/'.runtime/android-repository.xml').write_bytes(data)
    repository=ET.fromstring(data);packages=[]
    for name,filename in SELECTION.items():
        found=[]
        for package in repository.findall('remotePackage'):
            if package.get('path')!=name:continue
            channel=package.find('channelRef')
            if channel is not None and channel.get('ref')!='channel-0':continue
            for archive in package.findall('archives/archive'):
                if archive.findtext('host-os') not in (None,'windows'):continue
                complete=archive.find('complete')
                if complete is not None and complete.findtext('url')==filename:
                    revision='.'.join(package.findtext('revision/'+part) for part in ('major','minor','micro') if package.findtext('revision/'+part) is not None)
                    found.append({'path':name,'revision':revision,'url':'https://dl.google.com/android/repository/'+filename,'size':int(complete.findtext('size')),'publisher_sha1':complete.findtext('checksum'),'license':package.find('uses-license').get('ref')})
        if len(found)!=1:raise RuntimeError('SDK package selection is ambiguous or absent: '+name)
        packages.append(found[0])
    if {p['license'] for p in packages}!={'android-sdk-license'}:raise RuntimeError('Plan requires an additional or unexpected license')
    license_text=next(p.text for p in repository.findall('license') if p.get('id')=='android-sdk-license')
    (ROOT/'output/android-sdk-license.txt').write_text(license_text,encoding='utf-8')
    plan={'prepared_at':datetime.now(timezone.utc).isoformat(),'metadata_url':URL,'metadata_sha256':hashlib.sha256(data).hexdigest(),'sdk_directory':'.tools/android-sdk','sdk_user_directory':'.tools/android-user','license_url':'https://developer.android.com/studio#terms-and-conditions','license_copy':'output/android-sdk-license.txt','license_text_sha256':hashlib.sha256(license_text.encode()).hexdigest(),'license_accepted':False,'installation_started':False,'total_archive_bytes':sum(p['size'] for p in packages),'packages':packages,'android_studio_installed':False,'windows_compiler_installed':False}
    target=ROOT/'tools/android-sdk-plan.json'
    target.write_text(json.dumps(plan,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Prepared '+str(len(packages))+' Google SDK packages, '+str(round(plan['total_archive_bytes']/1024**2))+' MiB archives. License acceptance and installation have not occurred.')

if __name__=='__main__':main()
