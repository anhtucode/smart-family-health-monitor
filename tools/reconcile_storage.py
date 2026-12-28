"""Read-only reconciliation of local PPG, measurements and private source files."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import stat
import sys
import time
import uuid

import local_database as database

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / '.runtime/local-stack'
KEY = re.compile(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\.bin')
MAX_SIZE = {'raw': 4096 * 8, 'knowledge': 10 * 1024 * 1024}

# No account identifiers, questions, measurements, document titles or text.
# Capture all database views at one transaction snapshot. The filesystem is
# not transactional, so files recently created without rows are provisional.
SNAPSHOT = """
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SET LOCAL statement_timeout = '60s';
SELECT row_to_json(t) FROM (
    SELECT 'session' AS kind, s.session_id AS id, s.state,
           EXISTS (SELECT FROM health_measurements m WHERE m.session_id=s.session_id) AS measured
    FROM monitoring_sessions s
) t;
SELECT row_to_json(t) FROM (
    SELECT 'recording' AS kind, recording_id AS id, session_id AS parent,
           last_chunk_sequence AS last, total_sample_count AS total, expected_sample_count AS expected
    FROM ppg_recordings
) t;
SELECT row_to_json(t) FROM (
    SELECT 'raw' AS kind, chunk_id AS id, recording_id AS parent, chunk_sequence AS seq,
           start_sample_offset AS pos, storage_state AS state, sample_count AS samples,
           storage_ref AS ref, checksum AS sha
    FROM ppg_chunks ORDER BY recording_id,chunk_sequence
) t;
SELECT row_to_json(t) FROM (
    SELECT 'knowledge' AS kind, document_id AS id, storage_ref AS ref,
           content_sha256 AS sha, byte_size AS bytes
    FROM knowledge_documents
) t;
COMMIT;
"""


def is_link(meta):
    return stat.S_ISLNK(meta.st_mode) or bool(getattr(meta, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def file_problem(path, size, digest, limit):
    if type(size) is not int or not 0 < size <= limit or not re.fullmatch('[0-9a-f]{64}', digest or ''):
        return 'invalid_metadata'
    try:
        info = path.lstat()
        if is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return 'unsafe_file'
        if info.st_size != size:
            return 'size_mismatch'
        hasher = hashlib.sha256()
        with path.open('rb') as stream:
            remaining = size
            while remaining:
                block = stream.read(min(remaining, 65536))
                if not block:
                    return 'size_mismatch'
                remaining -= len(block)
                hasher.update(block)
            if stream.read(1):
                return 'size_mismatch'
        if hasher.hexdigest() != digest:
            return 'checksum_mismatch'
    except FileNotFoundError:
        return 'missing_file'
    except OSError:
        return 'unreadable_file'
    return None


def reconcile(rows, root, started):
    findings, counts, sessions, recordings = [], Counter(), {}, {}
    references = {kind: set() for kind in MAX_SIZE}
    for folder in references:
        directory = root / folder
        try:
            meta = directory.lstat()
        except FileNotFoundError:
            continue
        if is_link(meta) or not stat.S_ISDIR(meta.st_mode):
            raise RuntimeError('Unsafe storage directory')

    def report(level, code, row):
        findings.append(dict(level=level, code=code, kind=row['kind'], id=row['id']))

    for item in rows:
        kind = item['kind']
        counts[kind + '_rows'] += 1
        if kind == 'session':
            sessions[item['id']] = dict(item, raw=False)
            continue
        if kind == 'recording':
            recordings[item['id']] = dict(item, next_seq=0, offset=0, stored=0, gaps=False)
            continue
        if kind == 'raw':
            rec = recordings[item['parent']]
            session = sessions[rec['parent']]
            if item['seq'] != rec['next_seq']:
                report('error', 'sequence_gap', item)
            rec['next_seq'] = item['seq'] + 1
            if item['state'] != 'STORED':
                rec['gaps'] = True
                report('pending' if session['state']=='ACTIVE' else 'review',
                       'chunk_' + item['state'].lower(), item)
                continue
            samples = item['samples']
            if item['pos'] != rec['offset'] and not rec['gaps']:
                report('error', 'offset_mismatch', item)
            if item['pos'] is not None and item['pos'] < rec['offset'] and rec['gaps']:
                report('error', 'overlapping_samples', item)
            rec['gaps'] = False
            rec['offset'] = (item['pos'] or 0) + samples
            rec['stored'] += samples
            size = samples * 8
        else:
            size = item['bytes']
        key = item['ref']
        if not KEY.fullmatch(key or ''):
            report('error', 'invalid_reference', item)
            continue
        if key in references[kind]:
            report('error', 'duplicate_reference', item)
        references[kind].add(key)
        problem = file_problem(root / kind / key, size, item['sha'], MAX_SIZE[kind])
        if problem:
            report('error', problem, item)
        else:
            counts[kind + '_verified'] += 1
            if kind == 'raw':
                session['raw'] = True

    for rec in recordings.values():
        if rec['stored'] != rec['total']:
            report('error', 'stored_count_mismatch', rec)
        if rec['last'] is None:
            active = sessions[rec['parent']]['state'] == 'ACTIVE'
            report('pending' if active else 'review', 'manifest_absent', rec)
        elif rec['last']+1 != rec['next_seq'] or rec['offset'] != rec['expected'] or rec['total'] != rec['expected']:
            report('review', 'manifest_incomplete', rec)

    for session in sessions.values():
        if session['state']=='ACTIVE':
            counts['active_sessions'] += 1
        elif session['measured'] != session['raw']:
            report('review', 'measurements_only' if session['measured'] else 'raw_only', session)
        elif session['measured']:
            counts['closed_sessions_with_both'] += 1
        else:
            counts['closed_sessions_without_data'] += 1

    for kind, keys in references.items():
        directory = root / kind
        if not directory.exists():
            continue
        for path in directory.iterdir():
            if not KEY.fullmatch(path.name) or path.name in keys:
                continue
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            level = 'pending' if info.st_mtime > started - 300 else 'review'
            report(level, 'unreferenced_file', {'kind':kind,'id':path.name})
    return counts, findings


def main():
    if not database.running():
        raise RuntimeError('Start the project database first')
    config = database.load()
    if Path(database.sql(config, 'SHOW data_directory;')).resolve() != database.DATA.resolve():
        raise RuntimeError('Unexpected PostgreSQL instance')
    started = time.time()
    snapshot = database.sql(config, SNAPSHOT, 'family_health', app=True)
    counts, findings = reconcile((json.loads(line) for line in snapshot.splitlines() if line), PRIVATE, started)
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(),
                  run_id=uuid.uuid4().hex, read_only=True, counts=dict(counts),
                  levels=dict(Counter(item['level'] for item in findings)),
                  findings=dict(Counter(item['code'] for item in findings)),
                  requires_review=any(item['level'] != 'pending' for item in findings),
                  integrity_errors=any(item['level']=='error' for item in findings),
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    private = PRIVATE / ('reconciliation-' + report['run_id'] + '.json')
    with private.open('x', encoding='utf-8') as output:
        json.dump(dict(report, details=findings), output, indent=2)
    public = ROOT / 'output/storage-reconciliation.json'
    public.write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report, indent=2))
    return 2 if report['integrity_errors'] else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print(str(exc) if isinstance(exc, RuntimeError) else 'Reconciliation incomplete. Check the private runtime.',
              file=sys.stderr)
        sys.exit(1)
