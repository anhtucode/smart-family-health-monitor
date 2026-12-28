"""Linux x64 host commands. Run from the unpacked, verified server bundle."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import platform
import re
import secrets
import socket
import ssl
import subprocess
import tempfile
import time
import uuid

from probe import verify

BASE = Path(__file__).resolve().parent
PRIVATE = BASE / ".private"
DOTENV = BASE / ".env"
SECRETS = ("POSTGRES_PASSWORD", "APP_DB_PASSWORD", "MQTT_PASSWORD", "AI_SERVICE_KEY")
FLAGS = ["--server.port=0", "--app.mqtt.enabled=false", "--app.monitoring.jobs-enabled=false",
         "--app.notifications.jobs-enabled=false", "--app.realtime.jobs-enabled=false",
         "--app.knowledge.jobs-enabled=false"]


def check_host(value):
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if len(value) > 253 or not re.fullmatch(rf"{label}(?:\.{label})*\.[a-z]{{2,63}}", value):
        raise ValueError("Expected lowercase DNS hostname without protocol or port")
    return value


def config():
    env = dict(line.split("=", 1) for line in DOTENV.read_text().splitlines() if line.strip())
    if set(env) != {*SECRETS, "API_HOST", "MQTT_HOST", "BIND_IP"}:
        raise ValueError("Unexpected .env fields")
    for name in SECRETS:
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", env[name]):
            raise ValueError("Unexpected secret format for " + name)
    for name in ("API_HOST", "MQTT_HOST"):
        check_host(env[name])
    if env["API_HOST"] == env["MQTT_HOST"]:
        raise ValueError("Use two distinct hostnames")
    if str(ipaddress.IPv4Address(env["BIND_IP"])) not in ("127.0.0.1", "0.0.0.0"):
        raise ValueError("Use loopback or all IPv4 interfaces")
    return env


def compose(*args, capture=False):
    clean = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG")}
    push = PRIVATE / "push/push.properties"
    if push.is_file():
        clean["PUSH_REVISION"] = str(push.stat().st_mtime_ns)
    return subprocess.run(["docker", "compose", "--env-file", ".env", "-f", "compose.yaml", *args],
                          check=True, cwd=BASE, env=clean, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def store(path, data, uid=0):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
        os.fchown(tmp.fileno(), uid, uid)
    os.replace(tmp.name, path)


def private_json(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise ValueError("Expected a private regular JSON file up to 64 KiB")
    if os.name == "posix" and (path.stat().st_uid != 0 or path.stat().st_mode & 0o077):
        raise ValueError("Use root-owned credentials with mode 0600")
    try:
        data = json.loads(path.read_bytes())
    except (ValueError, RecursionError):
        raise ValueError("Invalid credential JSON") from None
    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        raise ValueError("Expected string credential fields")
    return data


def configure_push(fcm=None, wns=None, *, disable=False):
    if disable == bool(fcm or wns):
        raise ValueError("Select --fcm and/or --wns, or only --disable")
    lines = ["app.push.fcm.enabled=" + str(bool(fcm)).lower(),
             "app.push.wns.enabled=" + str(bool(wns)).lower()]
    filename = None
    if fcm:
        account = private_json(fcm)
        if (account.get("type") != "service_account"
                or account.get("token_uri") != "https://oauth2.googleapis.com/token"
                or not re.fullmatch(r"[a-z][a-z0-9-]{4,62}[a-z0-9]", account.get("project_id", ""))
                or not re.fullmatch(r"[\w.-]+@[\w.-]+\.gserviceaccount\.com", account.get("client_email", ""))
                or not re.fullmatch(r"-----BEGIN PRIVATE KEY-----\r?\n[A-Za-z0-9+/=\r\n]+"
                                    r"-----END PRIVATE KEY-----\s*", account.get("private_key", ""))):
            raise ValueError("Invalid Firebase service account fields")
        filename = "fcm-" + uuid.uuid4().hex + ".json"
        lines.append("app.push.fcm.service-account-file=/run/family-push/" + filename)
    if wns:
        data = private_json(wns)
        if (set(data) != {"tenant_id", "app_id", "client_secret"}
                or not re.fullmatch(r"[!-~]+", data["client_secret"])
                or any(s in data["client_secret"] for s in ("\\", "${", "#{"))):
            raise ValueError("Invalid WNS credential fields")
        for name in ("tenant_id", "app_id"):
            try:
                value = str(uuid.UUID(data[name]))
            except ValueError:
                raise ValueError("Expected WNS UUIDs") from None
            lines.append("app.push.wns." + name.replace("_", "-") + "=" + value)
        lines.append("app.push.wns.client-secret=" + data["client_secret"])
    folder = PRIVATE / "push"
    folder.mkdir(mode=0o700, exist_ok=True)
    os.chown(folder, 10001, 10001)
    if filename:
        store(folder / filename, json.dumps(account).encode(), 10001)
    store(folder / "push.properties", ("\n".join(lines) + "\n").encode("ascii"), 10001)
    for old in folder.glob("fcm-*.json"):
        if old.name != filename and re.fullmatch(r"fcm-[0-9a-f]{32}\.json", old.name):
            old.unlink()


def certificates(env, api_path, mqtt_path):
    items = []
    for key, name, uid, folder in (("API_HOST", "gateway", 0, api_path),
                                   ("MQTT_HOST", "broker", 1883, mqtt_path)):
        cert, private = folder / "fullchain.pem", folder / "privkey.pem"
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, private, password="")
        subprocess.run(["openssl", "verify", "-purpose", "sslserver", "-verify_hostname", env[key],
                        "-untrusted", cert, cert], check=True)
        items.append((name, uid, cert.read_bytes(), private.read_bytes()))
    for name, uid, chain, key in items:
        target = PRIVATE / name
        target.mkdir(mode=0o700, exist_ok=True)
        os.chown(target, uid, uid)
        store(target / "fullchain.pem", chain, uid)
        store(target / "privkey.pem", key, uid)


def password_entry(user, password):
    if not re.fullmatch(r"[a-z0-9-]+", user) or not re.fullmatch(r"[A-Za-z0-9_-]{20,120}", password):
        raise ValueError("Invalid broker credential format")
    target = PRIVATE / "broker/passwd"
    previous = target.read_bytes() if target.exists() else b""
    with tempfile.TemporaryDirectory(dir=PRIVATE) as folder:
        os.chown(folder, 1883, 1883)
        entry = Path(folder) / "entry"
        store(entry, f"{user}:{password}\n".encode(), 1883)
        compose("run", "--rm", "--no-deps", "-T", "--user", "1883:1883", "-v", folder + ":/staging",
                "--entrypoint", "mosquitto_passwd", "broker", "-U", "/staging/entry")
        hashed = entry.read_bytes().strip()
        if not hashed.startswith((user + ":$").encode()) or password.encode() in hashed or b"\n" in hashed:
            raise RuntimeError("Password conversion failed")
        kept = [line for line in previous.splitlines() if not line.startswith(user.encode() + b":")]
        store(target, b"\n".join(kept + [hashed]) + b"\n", 1883)


def provision(serial):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", serial):
        raise ValueError("Invalid device serial")
    folder = PRIVATE / "devices"
    folder.mkdir(mode=0o700, exist_ok=True)
    os.chown(folder, 10001, 10001)
    filename = serial + ".json"
    path = folder / filename
    if not path.exists():
        compose("run", "--rm", "--no-deps", "-T", "-v", str(folder) + ":/app/.runtime/export",
                "backend", *FLAGS, "--app.provision.serial=" + serial,
                "--app.provision.output=.runtime/export/" + filename)
    if path.is_symlink():
        raise ValueError("Unexpected enrollment symlink")
    path.chmod(0o600)
    data = json.loads(path.read_bytes())
    if data["serial_number"] != serial or str(uuid.UUID(data["device_id"])) != data["mqtt_username"]:
        raise ValueError("Enrollment mismatch")
    password_entry(data["mqtt_username"], data["mqtt_password"])
    compose("kill", "-s", "SIGHUP", "broker")
    print("Private enrollment file:", path)


def check_mqtt(host, port=8883, ca=None):
    ctx = ssl.create_default_context(cafile=ca)
    with socket.create_connection(("127.0.0.1", port), timeout=8) as raw:
        with ctx.wrap_socket(raw, server_hostname=host) as sock, sock.makefile("rb") as stream:
            # MQTT 3.1.1 CONNECT, clean session, no credentials.
            packet = b"\x00\x04MQTT\x04\x02\x00\x0a\x00\x05probe"
            sock.sendall(bytes([16, len(packet)]) + packet)
            if stream.read(4) not in (b"\x20\x02\x00\x05", b"\x20\x02\x00\x04"):
                raise RuntimeError("Expected MQTT anonymous access to be rejected")


def ready():
    script = """import json, urllib.request
for url in ("http://127.0.0.1:8080/actuator/health","http://127.0.0.1:8090/health"):
    if json.load(urllib.request.urlopen(url,timeout=4))["status"] != "UP":
        raise SystemExit(1)
"""
    for attempt in range(36):
        try:
            compose("exec", "-T", "ai", "python", "-c", script + "\n", capture=True)
            break
        except subprocess.CalledProcessError:
            if attempt == 35:
                raise
            time.sleep(4)
    compose("exec", "-T", "ai", "python", "bootstrap.py", "--check")
    sql = """SELECT string_agg(version,',' ORDER BY installed_rank)
             FROM flyway_schema_history WHERE success AND version IS NOT NULL;"""
    versions = compose("exec", "-T", "database", "psql", "-U", "postgres", "-d", "family_health",
                       "-Atc", sql, capture=True).strip()
    if versions != "1,2,3,4,5,6,7,8,9,10":
        raise RuntimeError("Unexpected Flyway migrations")
    print("Backend and AI healthy. Migrations V1-V10 verified.")


def main():
    if platform.system() != "Linux" or platform.machine() != "x86_64" or os.geteuid() != 0:
        raise SystemExit("Use a Linux x86_64 host with rootful Docker, as root.")
    import fcntl
    os.chdir(BASE)
    os.umask(0o077)
    PRIVATE.mkdir(mode=0o700, exist_ok=True)
    lock = (PRIVATE / "operator.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(required=True, dest="action")
    init = sub.add_parser("init")
    init.add_argument("api_host", type=check_host)
    init.add_argument("mqtt_host", type=check_host)
    for command in (init, sub.add_parser("certificates")):
        command.add_argument("api_tls", type=Path)
        command.add_argument("mqtt_tls", type=Path)
    for name in ("up", "check", "ps", "stop"):
        sub.add_parser(name)
    sub.add_parser("device").add_argument("serial")
    push = sub.add_parser("push")
    push.add_argument("--fcm", type=Path)
    push.add_argument("--wns", type=Path)
    push.add_argument("--disable", action="store_true")
    admin = sub.add_parser("knowledge")
    admin.add_argument("mode", choices=["grant", "revoke"])
    admin.add_argument("email")
    args = parser.parse_args()
    if args.action == "init":
        if DOTENV.exists() or args.api_host == args.mqtt_host or (PRIVATE / "broker/passwd").exists():
            raise SystemExit("Use distinct hostnames and a new installation. Existing secrets are preserved.")
        env = dict(API_HOST=args.api_host, MQTT_HOST=args.mqtt_host, BIND_IP="127.0.0.1")
        env.update({key: secrets.token_urlsafe(32) for key in SECRETS})
        certificates(env, args.api_tls, args.mqtt_tls)
        configure_push(disable=True)
        with DOTENV.open("x") as out:
            out.writelines(f"{key}={value}\n" for key, value in env.items())
        print("Initialized for loopback only.")
        return
    env = config()
    if args.action == "certificates":
        certificates(env, args.api_tls, args.mqtt_tls)
        compose("restart", "broker", "gateway")
    elif args.action == "push":
        try:
            configure_push(args.fcm, args.wns, disable=args.disable)
        except ValueError as exc:
            parser.error(str(exc))
        print("Push configuration saved. Run python3 deploy.py up to apply it.")
    elif args.action == "up":
        if not (PRIVATE / "push/push.properties").exists():
            configure_push(disable=True)
        compose("config", "--quiet")
        if not (PRIVATE / "broker/passwd").exists():
            password_entry("backend-service", env["MQTT_PASSWORD"])
        compose("up", "-d", "--build")
        ready()
        check_mqtt(env["MQTT_HOST"])
    elif args.action == "check":
        ready()
        check_mqtt(env["MQTT_HOST"])
        print(verify(env["API_HOST"]))
    elif args.action == "device":
        provision(args.serial)
    elif args.action == "knowledge":
        compose("run", "--rm", "--no-deps", "-T", "backend", *FLAGS,
                "--app.knowledge-admin.email=" + args.email, "--app.knowledge-admin.mode=" + args.mode)
    else:
        compose(args.action)


if __name__ == "__main__":
    main()
