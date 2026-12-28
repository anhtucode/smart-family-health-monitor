"""Report cross-build evidence separately from host tests and physical validation."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT=Path(__file__).resolve().parents[1]

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    sources=sorted(p for p in (ROOT/'firmware').rglob('*') if p.is_file() and '.pio' not in p.parts and (not p.name.startswith('sdkconfig.') or p.name=='sdkconfig.defaults'))
    newest=max(p.stat().st_mtime_ns for p in sources)
    build=ROOT/'firmware/.pio/build/esp32dev'
    log=ROOT/'.runtime/firmware-build.log'
    text=log.read_text(encoding='utf-8',errors='replace')
    if '[SUCCESS]' not in text or '[FAILED]' in text or log.stat().st_mtime_ns<newest:raise SystemExit('A fresh successful ESP32 cross-build is required.')
    artifacts=[build/n for n in ('firmware.elf','firmware.bin','bootloader.bin','partitions.bin')]
    if any(not p.is_file() or p.stat().st_mtime_ns<newest for p in artifacts[:2]):raise SystemExit('Firmware artifacts are stale or missing.')
    sdk=(ROOT/'firmware/sdkconfig.esp32dev').read_text(encoding='utf-8')
    if 'CONFIG_ESPTOOLPY_FLASHSIZE_4MB=y' not in sdk or 'CONFIG_COMPILER_CXX_EXCEPTIONS=y' not in sdk:raise SystemExit('Unexpected target build configuration.')
    host=json.loads((ROOT/'output/firmware-host-verification.json').read_text(encoding='utf-8'))
    for name,value in host['sources'].items():
        if digest(ROOT/name)!=value:raise SystemExit('Host test evidence is stale: '+name)
    config=json.loads((ROOT/'output/firmware-config-verification.json').read_text(encoding='utf-8'))
    for name,value in config['sources'].items():
        if digest(ROOT/name)!=value:raise SystemExit('NVS test evidence is stale: '+name)
    report={
        'generated_at':datetime.now(timezone.utc).isoformat(),
        'target':'esp32dev / ESP32 Dev Module / 4 MiB flash',
        'platformio':'6.2.0','platform':'espressif32@6.13.0','esp_idf':'5.5.3','gcc_xtensa':'14.2.0+20251107',
        'cross_build_passed':True,'core_assertions_passed':host['core_assertions_passed'],'wire_checksum_verified':host['wire_checksum_verified'],
        'configuration_tests_passed':config['tests_passed'],'synthetic_nvs_image_generated':config['synthetic_nvs_image_generated'],'private_directory_acl_verified':config['private_directory_acl_verified'],
        'ram_usage':re.search(r'RAM:.*',text)[0] if re.search(r'RAM:.*',text) else None,
        'flash_usage':re.search(r'Flash:.*',text)[0] if re.search(r'Flash:.*',text) else None,
        'artifacts':{str(p.relative_to(ROOT)):{'size':p.stat().st_size,'sha256':digest(p)} for p in artifacts},
        'sources':{str(p.relative_to(ROOT)):digest(p) for p in sources},
        'physical_device_tested':False,'device_flashed':False,'clinical_accuracy_validated':False,
        'not_yet_verified':['ESP32 boot, I2C, measured sample rate and actual signal quality','MQTT/TLS and START/STOP running on physical ESP32','power loss, FIFO overflow and extended hardware/network fault tests','NVS reading on actual ESP32','HR/SpO2 accuracy or clinical suitability'],
        'complete_system':False,
    }
    package=ROOT/'output/esp32-firmware.zip'
    with zipfile.ZipFile(package,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for p in artifacts[1:]:archive.write(p,p.name)
        archive.writestr('manifest.json',json.dumps({'target':report['target'],'esp_idf':report['esp_idf'],'firmware_version':'ESP32-MAX30102-0.1.0','private_configuration_included':False,'physical_device_tested':False,'flash_offsets':{'bootloader.bin':'0x1000','partitions.bin':'0x8000','firmware.bin':'0x10000'},'artifacts':{p.name:report['artifacts'][str(p.relative_to(ROOT))] for p in artifacts[1:]}},indent=2)+'\n')
        archive.writestr('README.txt','ESP32 Dev Module (esp32dev), 4 MiB flash. Cross-built successfully; not flashed or tested on hardware.\nNo NVS image, Wi-Fi credentials or MQTT password is included.\nSee docs/firmware.md in the project before preparing private NVS or using real hardware.\nDo not erase an existing device identity. Confirm the actual chip/board/COM port first.\n')
    report['public_package']={'path':str(package.relative_to(ROOT)),'sha256':digest(package),'private_configuration_included':False}
    (ROOT/'output/firmware-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('ESP32 cross-build verified; physical device and clinical validation remain unverified.')

if __name__=='__main__':main()
