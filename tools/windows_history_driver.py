"""Run native history callbacks against the synthetic live-history fixture."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import windows_release as win
from windows_evidence import verified_windows

STEPS = ['summary', 'older', 'newer', 'seven-days', 'alert-detail', 'read',
         'acknowledged', 'unread-filter', 'complete']
CAPTURES = ['history-summary.png', 'alert-detail.png', 'notification-acknowledged.png']


def inputs():
    paths = [Path(__file__), win.WIN / 'history_check.dart', win.WIN / 'native_check.dart',
             win.WIN / 'monitor_check.dart', win.REPORT]
    return {p.relative_to(win.ROOT).as_posix(): win.digest(p) for p in paths}


def run(profile, bearer, jar):
    if verified_windows(jar) != (True, True):
        raise RuntimeError('Rebuild and verify current Windows forms first')
    checked = inputs()
    release = json.loads(win.REPORT.read_text(encoding='utf-8'))
    work = Path(tempfile.mkdtemp(dir=win.ROOT / '.runtime/local-stack', prefix='native-history-'))
    print('Building independent native Windows history entry point', flush=True)
    win.assemble('windows/history_check.dart', work / 'build')
    app = work / 'app'
    shutil.copytree(win.OUT / release['folder'], app)
    shutil.copy2(work / 'build/windows/app.so', app / 'data/app.so')
    if win.inventory(work / 'build/flutter_assets') != win.inventory(app / 'data/flutter_assets'):
        raise RuntimeError('Native history asset mismatch')
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    with (work / 'native.log').open('xb') as log:
        result = subprocess.run([app / win.EXE], cwd=app, startupinfo=info,
            env=dict(os.environ, FH_HISTORY_PROFILE=profile, FH_HISTORY_BEARER=bearer),
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=220)
    trace = (app / 'progress.txt').read_text().splitlines() if (app / 'progress.txt').exists() else []
    if result.returncode or trace != STEPS:
        raise RuntimeError(f'Native history failed in private {work.name}, steps {trace}')
    if checked != inputs() or verified_windows(jar) != (True, True):
        raise RuntimeError('Windows verification inputs changed')
    captures = {}
    for name in CAPTURES:
        path = app / name
        if path.stat().st_size < 10000 or not path.read_bytes().startswith(b'\x89PNG\r\n\x1a\n'):
            raise RuntimeError('Missing native capture')
        shutil.copy2(path, win.OUT / 'local-windows' / name)
        captures[name] = win.digest(path)
    return dict(source_files=checked, steps=trace, captures=captures,
                test_aot_sha256=win.digest(app / 'data/app.so'), same_release_runner_and_assets=True,
                separate_dart_test_entry=True, physical_mouse_and_keyboard=False,
                callback_driven=True, external_push_verified=False)
