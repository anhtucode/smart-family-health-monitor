"""Build an allowlisted Linux bundle and test its unpacked contents without Docker Engine."""
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tarfile
import tempfile
import zipfile

from live_vps_gateway import run, ROOT, VPS
import deploy

OUT = ROOT / "output"
CLI = ROOT / ".tools/vps-check"
ARCHIVE = OUT / "family-health-linux-x64.tar.gz"
APP = "family-health/"
JAR_HASH = "abd7ff4018b4a579e869f1d403abaaef1b1a21c3bd85cb3f58b227426038fbd2"
SOURCES = """Caddyfile compose.yaml init.sql mosquitto.conf probe.py deploy.py
ai/Dockerfile ai/requirements.txt ai/bootstrap.py backend/Dockerfile README.md""".split()
MODULES = "__init__ app config embedding health_narration models orchestrator provider rag tools transport".split()


def ensure(test, reason):
    if not test:
        raise RuntimeError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def locked(path):
    return {name.lower().replace("-", "_"): (version, sha)
            for name, version, sha in re.findall(r"^([\w.-]+)==(\S+) --hash=sha256:([a-f0-9]{64})$",
                                                path.read_text(), re.M)}


def collect():
    files = {}

    def source(dest, path):
        data = path.read_text(encoding="utf-8-sig").encode()
        if dest.endswith(".py"):
            compile(data, dest, "exec")
        files[dest] = data

    for path in SOURCES:
        source(path, VPS / path)
    source("acl.conf", ROOT / "infrastructure/mqtt/acl.conf")
    for name in MODULES:
        path = "ai/assistant/" + name + ".py"
        source(path, ROOT / path)
    jar = ROOT / "backend/target/backend-0.1.0-SNAPSHOT.jar"
    files["backend/backend.jar"] = jar.read_bytes()
    ensure(digest(files["backend/backend.jar"]) == JAR_HASH, "Reverify backend artifact before updating lock")
    with zipfile.ZipFile(jar) as z:
        ensure(not any(name.lower().endswith((".pem", ".key", ".pfx", ".p12", ".env")) for name in z.namelist()),
               "Unexpected key material in backend")
    linux = locked(VPS / "ai/requirements.txt")
    win = locked(ROOT / "ai/requirements.txt")
    ensure(len(linux) == 18, "Incomplete AI lock")
    for name, (version, sha) in linux.items():
        ensure(win[name][0] == version and (name == "pydantic_core" or win[name][1] == sha),
               "Windows/Linux mismatch for " + name)
        matches = list((ROOT / ".tools/vps-wheels").glob(f"{name}-{version}-*.whl"))
        ensure(len(matches) == 1 and digest(matches[0].read_bytes()) == sha, "Wheel mismatch for " + name)
        files["ai/wheels/" + matches[0].name] = matches[0].read_bytes()
    files["SHA256SUMS"] = "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode()
    return files


def pack(files, path):
    with path.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=3) as target:
        with tarfile.open(mode="w|", fileobj=target) as tar:
            for name, data in sorted(files.items()):
                member = tarfile.TarInfo(APP + name)
                member.size = len(data)
                member.mode = 0o644
                tar.addfile(member, io.BytesIO(data))
    with tarfile.open(path, "r:gz") as tar:
        ensure(sorted(tar.getnames()) == sorted(APP + name for name in files), "Unexpected file list")
        for item in tar:
            ensure(item.isfile() and tar.extractfile(item).read() == files[item.name[len(APP):]], "Archive mismatch")
        tar.extractall(path.parent, filter="data")


def checks(folder, *, check_running_models=True):
    test = dict(API_HOST="api.example.test", MQTT_HOST="mqtt.example.test")
    test.update({key: secrets.token_urlsafe(32) for key in deploy.SECRETS})
    env = {k: v for k, v in os.environ.items() if k not in (*test, "BIND_IP", "PUSH_REVISION", "TEST_TLS", "UPSTREAM",
                                                           "GATEWAY_BIND", "API_PORT", "HTTPS_CERT", "HTTPS_KEY")}
    env.update(test)
    for name, expected in (("docker-compose.exe", "7a0e8c884521adfb5dbf7c6250f89172cd7f5cb68ce284c401cc3fe1a116f988"),
                           ("caddy.exe", "2622e239c79df700b0eb92cbd950d1edee365e155a7859f358f0e55f002df591")):
        ensure(digest((CLI / name).read_bytes()) == expected, "Tool integrity check failed for " + name)

    def execute(command, extra=None):
        result = subprocess.run(command, cwd=folder, env=dict(env, **(extra or {})), check=True,
                                capture_output=True, timeout=90)
        return result.stdout

    args = [CLI / "docker-compose.exe", "-f", "compose.yaml", "config", "--format", "json"]
    config = json.loads(execute(args))
    services = config["services"]
    ensure(set(services) == {"gateway", "database", "broker", "ai", "backend", "ollama"}, "Wrong services")
    for name, service in services.items():
        if name in ("backend", "ai", "ollama"):
            ensure(service["network_mode"] == "service:gateway", "Loopback namespace mismatch")
        if name not in ("gateway", "broker"):
            ensure(not service.get("ports"), "Private port published")
        else:
            ports = service["ports"]
            ensure(len(ports) == 1 and ports[0]["host_ip"] == "127.0.0.1" and
                   int(ports[0]["published"]) == (443 if name == "gateway" else 8883), "Unexpected binding")
        image = service.get("image") or (folder / name / "Dockerfile").read_text().splitlines()[0]
        ensure(re.search("@sha256:[0-9a-f]{64}$", image), "Unpinned image " + name)
    ensure(services["backend"]["environment"]["MQTT_URI"] == "ssl://mqtt.example.test:8883", "MQTT hostname")
    ensure(services["backend"]["environment"]["DATABASE_PASSWORD"] == test["APP_DB_PASSWORD"], "Database mapping")
    ensure("POSTGRES_PASSWORD" not in services["backend"]["environment"], "Admin credential in service")
    push = [(name, v) for name, service in services.items() for v in service.get("volumes", [])
            if v["target"] == "/run/family-push"]
    ensure(len(push) == 1 and push[0][0] == "backend" and push[0][1].get("read_only")
           and push[0][1]["source"].replace(chr(92), "/").endswith("/.private/push"),
           "Private push files require a read-only backend mount")
    backend = services["backend"]
    ensure(backend["environment"].get("SPRING_CONFIG_ADDITIONAL_LOCATION") ==
           "file:/run/family-push/push.properties" and not any(
               k.startswith(("WNS_", "FCM_")) for k in backend["environment"]), "Push configuration mismatch")
    label = "vn.familyhealth.push-revision"
    rotated = json.loads(execute(args, {"PUSH_REVISION": "2026"}))
    ensure(backend["labels"][label] == "initial" and rotated["services"]["backend"]["labels"][label] == "2026",
           "Push revision did not change")
    cfg = json.loads(execute([CLI / "caddy.exe", "adapt", "--config", "Caddyfile"]))
    encoded = json.dumps(cfg)
    ensure(cfg["admin"]["disabled"] and "127.0.0.1:8080" in encoded and "0.0.0.0:8443" in encoded,
           "Unexpected Caddy config")
    execute([sys.executable, "-m", "pip", "install", "--dry-run", "--ignore-installed", "--require-hashes",
             "--no-index", "--find-links=ai/wheels", "--only-binary=:all:", "--platform", "manylinux_2_17_x86_64",
             "--platform", "manylinux2014_x86_64", "--python-version", "3.13", "--abi", "cp313",
             "--implementation", "cp", "-r", "ai/requirements.txt"])
    if check_running_models:
        execute([sys.executable, "ai/bootstrap.py", "--check"], services["ai"]["environment"])
    for bad in ("localhost", "../path", "api.example.test:443", "api.test/../", "bad\napi.test", "-bad.test"):
        try:
            deploy.check_host(bad)
        except ValueError:
            continue
        raise RuntimeError("Accepted invalid host")
    return sorted(services)


def main():
    files = collect()
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        archive = Path(tmp) / ARCHIVE.name
        pack(files, archive)
        services = checks(Path(tmp) / APP)
        print("Verified extracted bundle, six services, loopback bindings, Linux dependencies and model locks.", flush=True)
        live = run()
        archive.replace(ARCHIVE)
    sha = digest(ARCHIVE.read_bytes())
    Path(str(ARCHIVE) + ".sha256").write_bytes(f"{sha}  {ARCHIVE.name}\n".encode())
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), file=ARCHIVE.name,
                  sha256=sha, bytes=ARCHIVE.stat().st_size, verified_entries=len(files),
                  compose_services=services, loopback_publish_only=True,
                  backend_sha256=JAR_HASH, linux_wheel_hashes_checked=18, local_model_digests_checked=2,
                  local_caddy_https_wss_and_mqtt=live, linux_containers_started=False,
                  push_mount_and_revision_verified=True, external_push_delivery_verified=False,
                  vps_deployed=False, public_dns_or_tls_verified=False, physical_sensor_tested=False)
    (OUT / "vps-verification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(ARCHIVE.name, sha)


if __name__ == "__main__":
    main()
