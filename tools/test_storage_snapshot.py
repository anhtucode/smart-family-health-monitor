"""Failure cases use synthetic files, never the live database or storage."""
import hashlib
import os
from pathlib import Path
import secrets
import tempfile
import unittest
import uuid

from cryptography.exceptions import InvalidTag
from storage_snapshot import objects, repair, transform, load_bundle, isolated_database, live, BLOCK


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.origin, self.dest = self.root / "source", self.root / "destination"
        for target in (self.origin, self.dest):
            for branch in ("knowledge", "raw"):
                (target / branch).mkdir(parents=True)
        self.payload = b"synthetic document"
        self.doc = self.row("knowledge", self.payload, bytes=len(self.payload))
        self.raw = self.row("raw", bytes(range(24)), samples=3, state="STORED")
        self.rows = [self.doc, self.raw]
        self.refs = dict(objects(self.rows))
        self.key = secrets.token_bytes(32)
        self.sealed = self.root / "ciphertext"
        self.out = self.root / "decoded"
        self.live_doc = self.dest / "knowledge" / self.doc["ref"]

    def row(self, kind, content, **details):
        key = str(uuid.uuid4()) + ".bin"
        (self.origin / kind / key).write_bytes(content)
        return dict(kind=kind, id=str(uuid.uuid4()), sha=hashlib.sha256(content).hexdigest(), ref=key, **details)

    def seal(self):
        transform(self.origin / "knowledge" / self.doc["ref"], self.sealed, self.key, "snapshot/name")

    def restore(self, **kwargs):
        return repair(self.rows, self.dest, self.refs, self.origin, **kwargs)

    def test_streaming_roundtrip(self):
        payload = secrets.token_bytes(BLOCK + 13)
        file = self.root / "data"
        file.write_bytes(payload)
        transform(file, self.sealed, self.key, "dump")
        self.assertFalse(payload in self.sealed.read_bytes())
        transform(self.sealed, self.out, self.key, "dump", decrypt=True)
        self.assertEqual(self.out.read_bytes(), payload)

    def test_wrong_key_and_swapped_files(self):
        self.seal()
        for key, label in ((bytes(32), "snapshot/name"), (self.key, "other/name"), (self.key, "snapshot/other")):
            with self.assertRaises(InvalidTag):
                transform(self.sealed, self.out, key, label, decrypt=True)
            self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob(".partial-*")))

    def test_modified_and_truncated_files(self):
        self.seal()
        data = self.sealed.read_bytes()
        for invalid in (data[:-1], data[:16] + bytes([data[16] ^ 1]) + data[17:], data[:9], data + b"x"):
            self.sealed.write_bytes(invalid)
            with self.assertRaises((InvalidTag, RuntimeError)):
                transform(self.sealed, self.out, self.key, "snapshot/name", decrypt=True)
            self.assertFalse(self.out.exists())

    def test_does_not_replace_target(self):
        self.seal()
        self.out.write_bytes(b"already exists")
        with self.assertRaises(FileExistsError):
            transform(self.sealed, self.out, self.key, "snapshot/name", decrypt=True)
        self.assertEqual(self.out.read_bytes(), b"already exists")

    def test_absent_only_and_dry_run(self):
        self.assertEqual(self.restore(), {"recoverable": 2})
        self.assertFalse(self.live_doc.exists())
        self.assertEqual(self.restore(apply=True), {"recoverable": 2, "restored": 2})
        self.assertEqual(self.live_doc.read_bytes(), self.payload)
        self.assertEqual(self.restore(apply=True), {"intact": 2})

    def test_mismatched_identity_or_bytes(self):
        self.doc["id"] = str(uuid.uuid4())
        self.raw["sha"] = "0" * 64
        self.assertEqual(self.restore(apply=True), {"not_in_snapshot": 2})
        self.assertFalse(self.live_doc.exists())

    def test_missing_storage_directory(self):
        (self.dest / "knowledge").rmdir()
        self.assertEqual(self.restore(), {"recoverable": 2})
        self.assertFalse((self.dest / "knowledge").exists())
        self.assertEqual(self.restore(apply=True)["restored"], 2)
        self.assertEqual(self.live_doc.read_bytes(), self.payload)

    def test_excludes_nonstored_chunks(self):
        for state in ("PENDING", "MISSING", "FAILED"):
            self.raw["state"] = state
            self.assertEqual(len(list(objects(self.rows))), 1)

    def test_corrupt_original_is_kept(self):
        self.live_doc.write_bytes(b"wrong")
        self.assertEqual(self.restore(apply=True)["existing_conflict"], 1)
        self.assertEqual(self.live_doc.read_bytes(), b"wrong")

    def test_no_publish_for_corrupt_backup(self):
        (self.origin / "knowledge" / self.doc["ref"]).write_bytes(b"wrong")
        with self.assertRaises(RuntimeError):
            self.restore(apply=True)
        self.assertFalse(self.live_doc.exists())

    def test_reject_hard_link(self):
        os.link(self.origin / "knowledge" / self.doc["ref"], self.live_doc)
        self.assertEqual(self.restore(apply=True)["existing_conflict"], 1)

    def test_reject_path_injection_and_duplicates(self):
        with self.assertRaises(RuntimeError):
            list(objects(self.rows + [self.doc]))
        for name in ("../outside", "a/b", "C:/file", "123", ""):
            self.doc["ref"] = name
            with self.assertRaises(RuntimeError):
                list(objects(self.rows))
            with self.assertRaises(RuntimeError):
                load_bundle(name)

    def test_controller_does_not_redirect_live_database(self):
        original = (live.DATA, live.CONFIG, live.PRIVATE)
        isolated = isolated_database(self.root)
        self.assertEqual((live.DATA, live.CONFIG, live.PRIVATE), original)
        self.assertEqual(isolated.DATA, self.root / "postgres/data")
        self.assertIsNot(isolated.initialize.__globals__, live.initialize.__globals__)


if __name__ == "__main__":
    unittest.main()
