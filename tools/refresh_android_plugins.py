"""Resolve the Android snapshot and synchronize generated plugin metadata, without an SDK."""
import hashlib
import json
from pathlib import Path
import subprocess
import prepare_android_build as prepare

ROOT=Path(__file__).resolve().parents[1]


def main():
    prepare.main()
    pointer=ROOT/'.runtime/android-build-current.json'
    state=json.loads(pointer.read_text(encoding='utf-8'))
    snapshot=(ROOT/state['path']).resolve()
    if not snapshot.is_relative_to((ROOT/'.runtime/android-build').resolve()):raise RuntimeError('Android build pointer escaped the project')
    with (ROOT/'.runtime/android-pub-get.log').open('wb') as log:
        result=subprocess.run(['powershell.exe','-NoProfile','-File',str(ROOT/'scripts/flutter.ps1'),'pub','get'],cwd=snapshot,stdout=log,stderr=subprocess.STDOUT,timeout=180,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:raise RuntimeError('Android dependency resolution failed; inspect .runtime/android-pub-get.log')
    registry=snapshot/'.flutter-plugins-dependencies'
    parsed=json.loads(registry.read_text(encoding='utf-8'))
    names={entry['name'] for entry in parsed['plugins']['android']}
    if not {'file_selector_android','firebase_core','firebase_messaging'}.issubset(names):raise RuntimeError('Required Android plugins are missing')
    for entries in parsed['plugins'].values():
        for entry in entries:
            path=Path(entry['path']).resolve()
            if not path.is_relative_to((ROOT/'.tools/pub-cache').resolve()) or not (path/'pubspec.yaml').is_file():raise RuntimeError('Plugin path is outside the project dependency cache')
    digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    if digest(snapshot/'pubspec.lock')!=digest(ROOT/'client/pubspec.lock'):raise RuntimeError('Snapshot resolved different package versions; resolve client dependencies first')
    (ROOT/'client/.flutter-plugins-dependencies').write_bytes(registry.read_bytes())
    # pub get rewrites generated files. Snapshot again from the shared app and
    # validated plugin registry so the source/metadata manifest remains exact.
    prepare.main()
    print('Android plugin registry synchronized; Windows project and system symlink settings were not changed.')


if __name__=='__main__':main()
