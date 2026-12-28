"""Backup and isolated recovery for the private Windows database and storage."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import stat
import sys
import tempfile
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

import local_database as live
from reconcile_storage import KEY, MAX_SIZE, SNAPSHOT, file_problem, is_link, reconcile

ROOT = live.ROOT
BASE = ROOT / ".runtime/recovery"
BUNDLES = BASE / "snapshots"
KEYS = BASE / "keys"
MAGIC = b"FH01"
BLOCK = 1024 * 1024
NAME = re.compile(r"\d{8}T\d{6}Z-[0-9a-f]{12}")
DB = "family_health"
LOCK = [str(n) for n in range(1, 11)]


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def folder(path, create=False):
    if create:
        path.mkdir(exist_ok=True)
    info = path.lstat()
    require(stat.S_ISDIR(info.st_mode) and not is_link(info), "Unexpected storage directory")
    return path


def regular(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not is_link(info),
            "Refusing a link or non-regular file")
    return info.st_size


def transform(source, target, key, label, *, decrypt=False):
    """Authenticate each file and its snapshot-relative name before publishing."""
    size = regular(source)
    with source.open("rb") as src, tempfile.NamedTemporaryFile(
            dir=target.parent, prefix=".partial-", delete=False) as dst:
        work = Path(dst.name)
        try:
            if decrypt:
                require(size >= 32 and src.read(4) == MAGIC, "Invalid encrypted header")
                nonce = src.read(12)
                src.seek(-16, os.SEEK_END)
                mode = modes.GCM(nonce, src.read(16))
                cipher = Cipher(algorithms.AES(key), mode).decryptor()
                src.seek(16)
                size -= 32
            else:
                nonce = secrets.token_bytes(12)
                dst.write(MAGIC + nonce)
                cipher = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
            cipher.authenticate_additional_data(MAGIC + label.encode("ascii"))
            while size:
                chunk = src.read(min(BLOCK, size))
                require(chunk, "Source was truncated")
                size -= len(chunk)
                dst.write(cipher.update(chunk))
            if not decrypt:
                require(not src.read(1), "Source size changed")
            dst.write(cipher.finalize())
            if not decrypt:
                dst.write(cipher.tag)
            dst.flush()
            os.fsync(dst.fileno())
        except BaseException:
            dst.close()
            work.unlink(missing_ok=True)
            raise
    try:
        # On Windows rename is atomic and refuses an existing destination.
        if os.name == "nt":
            os.rename(work, target)
        else:
            os.link(work, target)
    finally:
        work.unlink(missing_ok=True)


def live_config():
    require(live.running(), "Start the project database first")
    config = live.load()
    actual = Path(live.sql(config, "SHOW data_directory;")).resolve()
    require(actual == live.DATA.resolve(), "Unexpected PostgreSQL data directory")
    return config


def metadata(db, config):
    data = db.sql(config, SNAPSHOT, DB, app=True)
    return [json.loads(line) for line in data.splitlines() if line]


def objects(rows):
    seen = set()
    for row in rows:
        kind = row["kind"]
        if kind not in MAX_SIZE or (kind == "raw" and row["state"] != "STORED"):
            continue
        size = row["samples"] * 8 if kind == "raw" else row["bytes"]
        require(type(size) is int and 0 < size <= MAX_SIZE[kind] and
                KEY.fullmatch(row["ref"] or "") and re.fullmatch("[0-9a-f]{64}", row["sha"] or ""),
                "Invalid object metadata")
        rel = kind + "/" + row["ref"]
        require(rel not in seen, "Duplicate object reference")
        seen.add(rel)
        yield rel, (row["id"], size, row["sha"])


def check_blob(path, identity):
    _, size, sha = identity
    problem = file_problem(path, size, sha, size)
    require(not problem, "File does not match PostgreSQL metadata: " + str(problem))


def dataset(db, config):
    status = db.status(config)
    require(status["successful_flyway_versions"] == LOCK and status["actual_cosine_operator_verified"]
            and status["listen_addresses"] == "127.0.0.1" and not status["application_role_superuser"],
            "Unexpected restored database state")
    counts = db.sql(config, """
        SELECT json_build_object('measurements', (SELECT count(*) FROM health_measurements),
            'embeddings', (SELECT count(*) FROM document_chunks WHERE embedding IS NOT NULL),
            'documents', (SELECT count(*) FROM knowledge_documents),
            'chunks', (SELECT count(*) FROM ppg_chunks WHERE storage_state='STORED'),
            'sessions', (SELECT count(*) FROM monitoring_sessions));
    """, DB, app=True)
    return json.loads(counts)


def session_coverage(db, config):
    """Classify gaps by device test fixture and session state, never by user."""
    aggregate = db.sql(config, """
        WITH monitored AS (
          SELECT s.state,
            CASE WHEN d.serial_number NOT LIKE 'LOCAL-SYNTHETIC-%' THEN 'other'
                 WHEN d.firmware_version='CONTROLLED-AI-ARITHMETIC-FIXTURE' THEN 'ai_test'
                 WHEN d.firmware_version='SYNTHETIC-HISTORY-UI' THEN 'history_test'
                 WHEN d.firmware_version='SIMULATOR-SYNTHETIC-1' THEN 'simulator'
                 ELSE 'other' END AS source,
            (SELECT count(*) FROM health_measurements m WHERE m.session_id=s.session_id) AS n,
            CASE WHEN NOT EXISTS (SELECT FROM ppg_recordings r WHERE r.session_id=s.session_id)
                      THEN 'no_recording'
                 WHEN EXISTS (SELECT FROM ppg_recordings r WHERE r.session_id=s.session_id
                                   AND r.last_chunk_sequence IS NULL) THEN 'manifest_absent'
                 ELSE 'manifest_present' END AS ppg
          FROM monitoring_sessions s JOIN device_assignments a ON s.assignment_id=a.assignment_id
          JOIN devices d ON a.device_id=d.device_id
        )
        SELECT row_to_json(t) FROM (
          SELECT source,state,ppg,count(*) AS sessions,sum(n) AS measurements
          FROM monitored GROUP BY source,state,ppg ORDER BY source,state,ppg
        ) t;
    """, DB, app=True)
    return [json.loads(line) for line in aggregate.splitlines() if line]


def isolated_database(root):
    """Create a separate copy of the controller without changing the live module."""
    spec = importlib.util.spec_from_file_location("recovery_database", live.__file__)
    db = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(db)
    db.PRIVATE = root
    db.CONFIG = root / "database.json"
    db.DATABASE = root / "postgres"
    db.DATA = db.DATABASE / "data"
    return db


@contextmanager
def restored(dump, work, keep=False):
    root = work / "restored"
    root.mkdir()
    db = isolated_database(root)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    try:
        config = db.initialize(port)
        require(db.DATA.resolve().is_relative_to(work.resolve()) and db.DATA.resolve() != live.DATA.resolve(),
                "Refusing to restore outside the new cluster")
        # initialize() has verified the new server's port and data_directory.
        db.run(["pg_restore.exe", "--exit-on-error", "--single-transaction", "--no-password",
                "--dbname", DB, dump], config=config, timeout=1800)
        yield db, config, root
    finally:
        if (db.DATA / "postmaster.pid").exists():
            db.run(["pg_ctl.exe", "-D", db.DATA, "-m", "fast", "-w", "-t", "60", "stop"])
        require(not (db.DATA / "postmaster.pid").exists(), "Recovery cluster did not stop")
    if keep:
        target = BASE / ("staged-" + work.name)
        os.rename(root, target)
        print("Stopped recovery copy in .runtime/recovery/" + target.name)


@contextmanager
def workspace():
    tmp = Path(tempfile.mkdtemp(prefix="check-", dir=BASE))
    try:
        yield tmp
    finally:
        # Never clean up a cluster that might still be running.
        if not (tmp / "restored/postgres/data/postmaster.pid").exists():
            require(tmp.resolve().parent == BASE.resolve() and tmp.name.startswith("check-"),
                    "Refusing unexpected temporary directory")
            shutil.rmtree(tmp)


def audit(rows, root):
    counts, issues = reconcile(rows, root, time.time())
    require(not any(f["level"] == "error" for f in issues), "Reconciliation found an integrity error")
    return dict(verified_raw=counts["raw_verified"], verified_knowledge=counts["knowledge_verified"],
                findings=dict(Counter(item["code"] for item in issues)))


def backup():
    config = live_config()
    name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(6)
    key = secrets.token_bytes(32)
    with workspace() as work:
        bundle = work / "bundle"
        bundle.mkdir()
        dump = work / "database.dump"
        live.run(["pg_dump.exe", "--format=custom", "--no-password", "--lock-wait-timeout=30s",
                  "--file", dump, "--dbname", DB], config=config, timeout=1800)
        transform(dump, bundle / dump.name, key, name + "/" + dump.name)
        checked = work / "checked.dump"
        transform(bundle / dump.name, checked, key, name + "/" + dump.name, decrypt=True)
        # Use only the restored transaction snapshot for the inventory. A newer
        # write to the live database cannot cause files from two snapshots to mix.
        with restored(checked, work) as (db, c, root):
            rows = metadata(db, c)
            for kind in MAX_SIZE:
                (bundle / kind).mkdir()
                (root / kind).mkdir()
            for rel, identity in objects(rows):
                source = live.PRIVATE / rel
                folder(source.parent)
                check_blob(source, identity)
                transform(source, bundle / rel, key, name + "/" + rel)
                transform(bundle / rel, root / rel, key, name + "/" + rel, decrypt=True)
                check_blob(root / rel, identity)
            result = dict(snapshot=name, database=dataset(db, c), **audit(rows, root))
        with (KEYS / (name + ".key")).open("xb") as f:
            f.write(key)
            f.flush()
            os.fsync(f.fileno())
        os.rename(bundle, BUNDLES / name)
    return result


def load_bundle(name):
    require(NAME.fullmatch(name or ""), "Use a valid snapshot ID")
    path = folder(BUNDLES / name)
    key_path = KEYS / (name + ".key")
    require(regular(key_path) == 32, "Invalid recovery key")
    for kind in MAX_SIZE:
        folder(path / kind)
    return path, key_path.read_bytes()


def repair(rows, destination, available, source, apply=False):
    """Restore absent objects only, using the *current* database as authority."""
    plan = Counter()
    entries = list(objects(rows))
    for rel, identity in entries:
        target = destination / rel
        try:
            folder(target.parent)
        except FileNotFoundError:
            pass
        _, size, sha = identity
        error = file_problem(target, size, sha, size)
        if error is None:
            plan["intact"] += 1
            continue
        if error != "missing_file":
            plan["existing_conflict"] += 1
            continue
        if available.get(rel) != identity:
            plan["not_in_snapshot"] += 1
            continue
        origin = source / rel
        check_blob(origin, identity)
        plan["recoverable"] += 1
        if apply:
            folder(target.parent, create=True)
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".restore-", delete=False) as dst:
                tmp = Path(dst.name)
                try:
                    with origin.open("rb") as f:
                        shutil.copyfileobj(f, dst, BLOCK)
                    dst.flush()
                    os.fsync(dst.fileno())
                except BaseException:
                    dst.close()
                    tmp.unlink(missing_ok=True)
                    raise
            try:
                check_blob(tmp, identity)
                if os.name == "nt":
                    os.rename(tmp, target)
                else:
                    os.link(tmp, target)
                    tmp.unlink()
                check_blob(target, identity)
                plan["restored"] += 1
            finally:
                tmp.unlink(missing_ok=True)
    return dict(plan)


def recover(name, action):
    bundle, key = load_bundle(name)
    with workspace() as work:
        dump = work / "database.dump"
        transform(bundle / dump.name, dump, key, name + "/" + dump.name, decrypt=True)
        with restored(dump, work, keep=action == "stage") as (db, c, root):
            rows = metadata(db, c)
            available = dict(objects(rows))
            for kind in MAX_SIZE:
                (root / kind).mkdir()
            for rel, identity in available.items():
                require(regular(bundle / rel) == identity[1] + 32, "Unexpected encrypted file size")
                transform(bundle / rel, root / rel, key, name + "/" + rel, decrypt=True)
                check_blob(root / rel, identity)
            result = dict(snapshot=name, database=dataset(db, c), **audit(rows, root))
            if action in ("plan", "repair"):
                active = live_config()
                current = metadata(live, active)
                result["files"] = repair(current, live.PRIVATE, available, root, apply=action == "repair")
            if action == "drill":
                result["coverage"] = session_coverage(db, c)
                # Only move files in the new temporary copy. No write to live storage.
                saved = work / "saved"
                saved.mkdir()
                missing = []
                for kind in MAX_SIZE:
                    (saved / kind).mkdir()
                    rel = next((r for r in available if r.startswith(kind + "/")), None)
                    require(rel, "Recovery drill needs a stored PPG chunk and a document")
                    missing.append(rel)
                    os.rename(root / rel, work / (kind + "-held.bin"))
                _, errors = reconcile(rows, root, time.time())
                require(sum(e["code"] == "missing_file" for e in errors) == 2, "Missing file detection failed")
                # Re-read the two original encrypted objects, independent of the moved files.
                for rel in missing:
                    transform(bundle / rel, saved / rel, key, name + "/" + rel, decrypt=True)
                plan = repair(rows, root, available, saved)
                fixed = repair(rows, root, available, saved, apply=True)
                repeated = repair(rows, root, available, saved, apply=True)
                for rel in missing:
                    held = work / (rel.split("/")[0] + "-held.bin")
                    require(held.read_bytes() == (root / rel).read_bytes(), "Recovered bytes differ")
                require(plan.get("recoverable") == fixed.get("restored") == 2
                        and repeated.get("restored", 0) == 0 and audit(rows, root) ==
                        {k: result[k] for k in ("verified_raw", "verified_knowledge", "findings")},
                        "Recovery drill did not restore the exact original state")
                result["drill"] = dict(missing_detected=len(missing), restored=fixed["restored"],
                                       repeat_writes=repeated.get("restored", 0), byte_comparison_passed=True,
                                       live_files_modified=False, database_replaced=False)
        return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["backup", "list", "verify", "drill", "stage", "plan", "repair"])
    parser.add_argument("snapshot", nargs="?")
    args = parser.parse_args()
    folder(BASE)
    folder(BUNDLES, create=True)
    folder(KEYS, create=True)
    if args.action == "list":
        for path in sorted(BUNDLES.iterdir()):
            if NAME.fullmatch(path.name):
                print(path.name)
        return 0
    if args.action == "backup":
        require(not args.snapshot, "Backup creates its own snapshot ID")
        result = backup()
    else:
        result = recover(args.snapshot, args.action)
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), action=args.action, **result)
    if args.action == "drill":
        report.update(postgresql_recovery_isolated=True, flyway_versions=LOCK, pgvector_verified=True,
                      script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                      encrypted_snapshot=True, physical_sensor_tested=False, offsite_backup=False)
        (ROOT / "output/storage-recovery-verification.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if result.get("files", {}).get("existing_conflict") or result.get("files", {}).get("not_in_snapshot"):
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except InvalidTag:
        sys.exit("Snapshot authentication failed. Check the key and encrypted files.")
    except Exception as exc:
        print(str(exc) if isinstance(exc, RuntimeError) else "Storage operation incomplete: " + type(exc).__name__,
              file=sys.stderr)
        sys.exit(1)
