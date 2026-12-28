"""Compile real firmware core on the host; never opens a serial port or flashes a board."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / '.runtime/firmware-host'

def main() -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    compiler = shutil.which('g++') or r'C:\Strawberry\c\bin\g++.exe'
    cc = str(Path(compiler).with_name('gcc.exe'))
    sdk = ROOT / '.tools/platformio/packages/framework-espidf/components/json/cJSON'
    core = ROOT / 'firmware/components/device_core'
    vendor = ROOT / 'firmware/components/maxim_reference'
    env = dict(os.environ, PATH=str(Path(compiler).parent) + os.pathsep + os.environ['PATH'])
    commands = [
        [cc, '-std=c99', '-O1', '-I'+str(sdk), '-c', str(sdk/'cJSON.c'), '-o', str(BUILD/'cJSON.o')],
        [compiler, '-std=c++17', '-O1', '-Wall', '-Wextra', '-Werror=misleading-indentation', '-I'+str(sdk), '-I'+str(core), '-I'+str(vendor), str(core/'device_core.cpp'), str(vendor/'spo2_algorithm.cpp'), str(ROOT/'firmware/tests/core_test.cpp'), str(BUILD/'cJSON.o'), '-o', str(BUILD/'core_test.exe')],
        [str(BUILD/'core_test.exe'), str(BUILD/'wire.json')],
    ]
    with (BUILD/'test.log').open('w', encoding='utf-8') as log:
        for command in commands:
            result = subprocess.run(command, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            log.write(result.stdout);log.flush()
            if result.returncode:
                raise SystemExit(result.stdout)
    fixture = json.loads((BUILD/'wire.json').read_text(encoding='utf-8'))
    raw = fixture['raw']
    sample_bytes = b''.join(int(s[k]).to_bytes(4,'big') for s in raw['samples'] for k in ('red','ir'))
    assert raw['checksum'] == hashlib.sha256(sample_bytes).hexdigest()
    assert raw['total_sample_count']==raw['sample_count']==2 and raw['is_final']
    assert fixture['offline']['occurred_at'] is None
    assert len(fixture['command'])==8 and fixture['command']['requested_at']
    golden=json.loads((ROOT/'backend/src/test/resources/firmware-wire.json').read_text(encoding='utf-8'))
    assert fixture==golden, 'Backend firmware fixture differs from actual C++ serializer output'
    text = (BUILD/'test.log').read_text(encoding='utf-8')
    assertions = int(re.search(r'PASS (\d+) firmware core assertions', text)[1])
    sources=sorted(p for p in (ROOT/'firmware').rglob('*') if p.is_file() and '.pio' not in p.parts and not p.name.startswith('sdkconfig.'))
    report = {'generated_at':datetime.now(timezone.utc).isoformat(),'core_assertions_passed':assertions,'wire_checksum_verified':True,'physical_device_tested':False,'clinical_accuracy_validated':False,'commands':commands,'sources':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}}
    (ROOT/'output/firmware-host-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'PASS: {assertions} firmware core assertions and raw SHA-256 wire check')

if __name__=='__main__':main()
