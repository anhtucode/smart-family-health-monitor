"""Install the official checksum-pinned Gradle wrapper into the generated Android project."""
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
spec=json.loads((ROOT/'tools/gradle-runtime.json').read_text(encoding='utf-8'))
target=ROOT/'client/android/gradle/wrapper/gradle-wrapper.jar'
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
if target.is_file() and digest(target)==spec['wrapper_jar_sha256']:
    print('Official Gradle wrapper SHA-256 already matches.')
else:
    request=urllib.request.Request(spec['wrapper_jar_url'],headers={'User-Agent':'SmartFamilyHealth-Bootstrap/1'})
    data=urllib.request.urlopen(request,timeout=30).read(1000001)
    if len(data)>1000000 or hashlib.sha256(data).hexdigest()!=spec['wrapper_jar_sha256']:raise SystemExit('Official wrapper checksum mismatch')
    if target.exists():
        old=ROOT/'.runtime'/('gradle-wrapper-'+digest(target)+'.jar')
        if not old.exists():old.write_bytes(target.read_bytes())
    temporary=target.with_suffix('.download')
    temporary.write_bytes(data);temporary.replace(target)
    print('Official Gradle wrapper SHA-256 verified; earlier wrapper retained in .runtime.')
