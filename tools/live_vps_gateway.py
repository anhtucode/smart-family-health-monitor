"""Run only a temporary Caddy process, on loopback, against the existing HTTPS stack."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
VPS = ROOT / "infrastructure/vps"
PRIVATE = ROOT / ".runtime/local-stack"
sys.path.insert(0, str(VPS))
from probe import verify
from deploy import check_mqtt


def run():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    binary = ROOT / ".tools/vps-check/caddy.exe"
    ca = (PRIVATE / "tls/ca.pem").as_posix()
    with tempfile.TemporaryDirectory(dir=PRIVATE) as folder:
        env = dict(os.environ, APPDATA=folder, LOCALAPPDATA=folder, XDG_DATA_HOME=folder,
                   XDG_CONFIG_HOME=folder, API_HOST="localhost", API_PORT=str(port),
                   GATEWAY_BIND="127.0.0.1", UPSTREAM="https://localhost:8443",
                   HTTPS_CERT=(PRIVATE / "mqtt/server-chain.pem").as_posix(),
                   HTTPS_KEY=(PRIVATE / "mqtt/server-key.pem").as_posix(),
                   TEST_TLS='tls_trust_pool file "' + ca + '"')
        args = dict(cwd=folder, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        config = ["--config", str(VPS / "Caddyfile")]
        subprocess.run([binary, "validate", *config], check=True, **args)
        with (PRIVATE / "vps-gateway-test.log").open("wb") as log:
            proc = subprocess.Popen([binary, "run", *config], stdout=log, stderr=log, **args)
            try:
                for _ in range(80):
                    if proc.poll() is not None:
                        raise RuntimeError("Caddy stopped before probe")
                    try:
                        with socket.create_connection(("127.0.0.1", port), 0.5):
                            break
                    except OSError:
                        time.sleep(.15)
                result = verify("localhost", port, ca)
                check_mqtt("localhost", 18883, ca)
                result["mqtt_tls_denies_anonymous"] = True
            finally:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(10)
    print(json.dumps(result))
    return result


if __name__ == "__main__":
    run()
