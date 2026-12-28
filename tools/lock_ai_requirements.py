"""Create a reproducible hashed wheel lock from pip's installation provenance report."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
report = json.loads((root / '.runtime/ai-pip-install.json').read_text(encoding='utf-8'))
packages = []
for item in report['install']:
    url = item['download_info']['url']
    if not url.startswith('https://files.pythonhosted.org/') or not url.endswith('.whl'):
        raise SystemExit('Expected official PyPI wheels only')
    digest = item['download_info']['archive_info']['hashes']['sha256']
    packages.append(f"{item['metadata']['name']}=={item['metadata']['version']} --hash=sha256:{digest}")
target = root / 'ai/requirements.txt'
target.write_text('# Locked for CPython 3.13 Windows x64; regenerate for another platform.\n' + '\n'.join(sorted(packages, key=str.lower)) + '\n', encoding='utf-8')
print(f'Locked {len(packages)} wheels with SHA-256 from pip provenance')
