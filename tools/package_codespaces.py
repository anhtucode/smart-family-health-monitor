"""Package a separate, allowlisted Codespaces demo; never change the local runtime."""
from datetime import datetime, timezone
import json
import io
import os
import re
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import zipfile

import package_vps as base

sys.path.insert(0, str(base.ROOT / "infrastructure/codespaces"))
import demo

SOURCE = base.ROOT / "infrastructure/codespaces"
ARCHIVE = base.OUT / "family-health-codespaces-demo.tar.gz"


def collect():
    files = base.collect()
    with zipfile.ZipFile(io.BytesIO(files["backend/backend.jar"])) as jar:
        base.ensure("BOOT-INF/classes/vn/familyhealth/simulator/DeviceSimulator.class" in jar.namelist()
                    and "org/springframework/boot/loader/launch/PropertiesLauncher.class" in jar.namelist(),
                    "Simulator entry point missing from the verified backend JAR")
    for name, source in {
        ".devcontainer/devcontainer.json": "devcontainer.json",
        "Caddyfile.codespaces": "Caddyfile",
        "demo.py": "demo.py",
        ".gitignore": ".gitignore",
        "README.md": "README.md",
    }.items():
        data = (SOURCE / source).read_text(encoding="utf-8-sig").encode()
        if name.endswith(".py"):
            compile(data, name, "exec")
        files[name] = data
    files.pop("SHA256SUMS")
    files["SHA256SUMS"] = "".join(f"{base.digest(files[k])}  {k}\n" for k in sorted(files)).encode()
    return files


def check_compose(folder):
    """Validate the transformed deployment with the real Compose parser, no Engine."""
    env = {k:v for k,v in os.environ.items() if k not in
           (*base.deploy.SECRETS,"API_HOST","MQTT_HOST","BIND_IP","PUSH_REVISION")}
    env.update({k:secrets.token_urlsafe(32) for k in base.deploy.SECRETS})
    env.update(API_HOST="demo-8443.example.test",MQTT_HOST="broker.family-demo.test",BIND_IP="127.0.0.1")
    def parse(path):
        result = subprocess.run([base.CLI/"docker-compose.exe","-f",str(path),"config","--format","json"],
                                cwd=folder,env=env,check=True,capture_output=True,text=True)
        return json.loads(result.stdout)
    config = demo.adapt(parse(folder/"compose.yaml"),folder)
    path = folder/"compose.codespaces.test.json"
    try:
        path.write_text(json.dumps(config),encoding="utf-8")
        actual = parse(path)
    finally:
        path.unlink(missing_ok=True)
    services = actual["services"]
    base.ensure(len(services) == 6,"Missing demo service")
    ports = [(name,p) for name,s in services.items() for p in s.get("ports",[])]
    base.ensure(len(ports) == 1 and ports[0][0] == "gateway" and
                ports[0][1]["host_ip"] == "127.0.0.1" and
                int(ports[0][1]["published"]) == 8443,"Unexpected exposed demo port")
    base.ensure(not actual.get("volumes"),"Demo data must stay in workspace bind mounts")
    for name in ("backend","ai","ollama"):
        base.ensure(services[name]["network_mode"] == "service:gateway","Private namespace changed")
    backend = services["backend"]
    base.ensure(backend["environment"]["MQTT_CA_FILE"] == "/run/demo-ca.pem" and
                any(v["target"] == "/run/demo-ca.pem" and v.get("read_only")
                    for v in backend["volumes"]),"MQTT CA trust missing")
    targets = {v["target"] for s in services.values() for v in s.get("volumes",[])}
    base.ensure("/etc/tls" not in targets,"Public gateway certificate mount leaked into demo")
    return sorted(services)


def main():
    files = collect()
    tests = subprocess.run([sys.executable,str(base.ROOT/"tools/test_codespaces.py")],
                           cwd=base.ROOT,check=True,capture_output=True,text=True)
    count = re.search(r"Ran (\d+) tests",tests.stderr)
    base.ensure(count is not None,"Codespaces operator tests did not run")
    with tempfile.TemporaryDirectory(dir=base.OUT) as work:
        archive = Path(work) / ARCHIVE.name
        base.pack(files, archive)
        folder = Path(work) / base.APP
        # Reuse existing Linux dependency/model checks, without starting local services.
        services = base.checks(folder,check_running_models=False)
        check_compose(folder)
        result = subprocess.run([base.CLI / "caddy.exe", "adapt", "--config", "Caddyfile.codespaces"],
                                cwd=folder, check=True, capture_output=True, text=True)
        gateway = json.loads(result.stdout)
        encoded = json.dumps(gateway)
        base.ensure(gateway["admin"]["disabled"] and "127.0.0.1:8080" in encoded,
                    "Demo gateway configuration mismatch")
        archive.replace(ARCHIVE)
    sha = base.digest(ARCHIVE.read_bytes())
    Path(str(ARCHIVE) + ".sha256").write_bytes(f"{sha}  {ARCHIVE.name}\n".encode())
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), file=ARCHIVE.name,
                  sha256=sha, bytes=ARCHIVE.stat().st_size, verified_entries=len(files),
                  compose_services=services, backend_sha256=base.JAR_HASH,
                  linux_wheel_hashes_checked=18, running_models_checked=False,
                  gateway_config_parsed=True, linux_containers_started=False,
                  transformed_compose_parsed=True, only_loopback_8443_published=True,
                  operator_tests_passed=int(count[1]),simulator_main_class_present=True,
                  simulator_linux_runtime_verified=False,
                  codespace_created=False, external_https_verified=False,
                  external_wss_verified=False, external_push_verified=False,
                  existing_local_runtime_changed=False)
    (base.OUT / "codespaces-preparation.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(ARCHIVE.name, sha, len(files), "verified entries; not deployed")


if __name__ == "__main__":
    main()
