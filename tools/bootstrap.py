"""Download verified, project-local build tools. Never change the machine PATH."""
import hashlib,json,re,urllib.request,zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
TOOLS=ROOT/'.tools'
TOOLS.mkdir(exist_ok=True)
def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'SmartFamilyHealth-Bootstrap/1'}),timeout=120) as response:
        return response.read()
def archive(url,path,expected,algorithm='sha256'):
    if not path.exists():
        print('Downloading',path.name,flush=True)
        data=fetch(url)
        if hashlib.new(algorithm,data).hexdigest().lower()!=expected.lower():raise RuntimeError('Checksum mismatch: '+path.name)
        path.write_bytes(data)
    if hashlib.new(algorithm,path.read_bytes()).hexdigest().lower()!=expected.lower():raise RuntimeError('Cached checksum mismatch')
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not (TOOLS/name).resolve().is_relative_to(TOOLS.resolve()):raise RuntimeError('Unsafe archive member')
        z.extractall(TOOLS)

lock=TOOLS/'toolchain.json'
if lock.exists():
    config=json.loads(lock.read_text())
    if (Path(config['java_home'])/'bin/javac.exe').exists() and Path(config['maven']).exists():
        print(json.dumps(config,indent=2));raise SystemExit(0)
assets=json.loads(fetch('https://api.adoptium.net/v3/assets/latest/21/hotspot?architecture=x64&image_type=jdk&os=windows&vendor=eclipse'))
package=assets[0]['binary']['package']
archive(package['link'],TOOLS/'jdk21.zip',package['checksum'])
version='3.9.11'
base=f'https://archive.apache.org/dist/maven/maven-3/{version}/binaries/apache-maven-{version}-bin.zip'
checksum=fetch(base+'.sha512').decode().split()[0]
archive(base,TOOLS/'maven.zip',checksum,'sha512')
metadata=fetch('https://repo.maven.apache.org/maven2/org/springframework/boot/spring-boot-starter-parent/maven-metadata.xml').decode()
versions=re.findall(r'<version>(3\.5\.\d+)</version>',metadata)
boot='3.5.16'
if boot not in versions:raise RuntimeError('Pinned Spring Boot version is not available from Maven Central')
java_home=next(p.parent.parent for p in TOOLS.glob('jdk*/bin/javac.exe'))
config={'java_home':str(java_home),'maven':str(TOOLS/f'apache-maven-{version}/bin/mvn.cmd'),'spring_boot':boot,'jdk_sha256':package['checksum'],'maven_sha512':checksum}
lock.write_text(json.dumps(config,indent=2))
print(json.dumps(config,indent=2),flush=True)
