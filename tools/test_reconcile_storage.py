"""Use temporary files only. Never alter a running storage directory."""
import hashlib
import os
from pathlib import Path
import tempfile
import time
import unittest
import uuid
from reconcile_storage import reconcile


class StorageCheck(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for branch in ('raw', 'knowledge'):
            (self.root / branch).mkdir()
        self.session = dict(kind='session', id='session', state='COMPLETED', measured=True)
        self.recording = dict(kind='recording', id='r', parent='session', last=0, expected=2, total=2)
        self.chunk = self.blob('raw', bytes(16), parent='r', state='STORED', samples=2, seq=0, pos=0)
        self.doc = self.blob('knowledge', b'Test only', bytes=9)
        self.rows = [self.session, self.recording, self.chunk, self.doc]

    def blob(self, kind, payload, **extra):
        key = str(uuid.uuid4())+'.bin'
        (self.root/kind/key).write_bytes(payload)
        return dict(kind=kind, id=str(uuid.uuid4()), ref=key,
                    sha=hashlib.sha256(payload).hexdigest(), **extra)

    def audit(self):
        counts, findings = reconcile(self.rows, self.root, time.time())
        return counts, {row['code']: row['level'] for row in findings}

    def test_verified_without_changes(self):
        counts, issues = self.audit()
        self.assertEqual(issues, {})
        self.assertEqual(counts['raw_verified'], 1)
        self.assertEqual(counts['knowledge_verified'], 1)
        self.assertEqual(counts['closed_sessions_with_both'], 1)
        self.assertEqual((self.root/'raw'/self.chunk['ref']).read_bytes(), bytes(16))

    def test_both_file_sizes_and_checksums(self):
        (self.root/'raw'/self.chunk['ref']).write_bytes(bytes(8))
        (self.root/'knowledge'/self.doc['ref']).write_bytes(b'Wrong txt')
        issues = self.audit()[1]
        self.assertEqual(issues['size_mismatch'], 'error')
        self.assertEqual(issues['checksum_mismatch'], 'error')
        self.assertEqual(issues['measurements_only'], 'review')

    def test_missing_raw_and_unsafe_reference(self):
        (self.root/'raw'/self.chunk['ref']).unlink()
        self.doc['ref'] = '../raw/unsafe.bin'
        issues = self.audit()[1]
        self.assertEqual(issues['invalid_reference'], 'error')
        self.assertEqual(issues['missing_file'], 'error')

    def test_old_and_new_orphan_files_are_kept(self):
        key = self.blob('raw', b'orphan')['ref']
        path = self.root/'raw'/key
        self.assertEqual(self.audit()[1]['unreferenced_file'], 'pending')
        old = time.time() - 600
        os.utime(path, (old,old))
        self.assertEqual(self.audit()[1]['unreferenced_file'], 'review')
        self.assertEqual(path.read_bytes(),b'orphan')

    def test_session_state_and_manifest(self):
        self.session['measured'] = False
        self.recording.update(last=None, expected=None)
        self.assertEqual(self.audit()[1], {'raw_only':'review', 'manifest_absent':'review'})
        self.session['state']='ACTIVE'
        self.assertEqual(self.audit()[1], {'manifest_absent':'pending'})

    def test_order_offset_and_count_mismatch(self):
        self.chunk.update(seq=1,pos=3)
        self.recording['total'] = 9
        self.assertEqual(self.audit()[1], {
            'sequence_gap':'error','offset_mismatch':'error',
            'stored_count_mismatch':'error','manifest_incomplete':'review'})

    def test_missing_chunk_is_not_a_file(self):
        self.recording.update(last=1,expected=6)
        self.rows.append(dict(kind='raw',id='gap',parent='r',state='MISSING',seq=1))
        self.assertEqual(self.audit()[1], {'chunk_missing':'review', 'manifest_incomplete':'review'})

    def test_duplicated_reference(self):
        self.rows.append(dict(self.doc, id='other'))
        self.assertEqual(self.audit()[1], {'duplicate_reference':'error'})

    def test_closed_session_with_measurements_only(self):
        self.rows = [self.session]
        self.assertEqual(self.audit()[1]['measurements_only'],'review')


if __name__=='__main__':
    unittest.main()
