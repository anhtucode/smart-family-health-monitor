"""Codespaces-only demo operator. Uses the unchanged server images and AI models."""
import argparse
import json
import os
from pathlib import Path
import platform
import re
import secrets
import subprocess
import tempfile
import uuid

import deploy as server

BASE = Path(__file__).resolve().parent
PRIVATE = BASE / ".private"
ENV = BASE / ".env"
COMPOSE = PRIVATE / "compose.codespaces.json"


def api_host():
    if os.environ.get("CODESPACES") != "true":
        raise ValueError("Run inside the intended GitHub Codespace")
    name = os.environ.get("CODESPACE_NAME", "")
    domain = os.environ.get("GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN", "")
    server.check_host(name + "." + domain)
    return server.check_host(name + "-8443." + domain)


def compose(*args, capture=False):
    env = {k:v for k,v in os.environ.items() if k in ("PATH","HOME","LANG")}
    return subprocess.run(["docker","compose","--project-directory",str(BASE),
        "--env-file",str(ENV),"-f",str(COMPOSE),*args],cwd=BASE,env=env,text=True,
        check=True,stdout=subprocess.PIPE if capture else None).stdout


def adapt(config, base):
    """Only deployment settings change. Backend and AI artifacts are reused."""
    services = config["services"]
    config["name"] = "family-health-demo"
    config["networks"] = {"default": {}}
    config.pop("volumes", None)
    gateway = services["gateway"]
    gateway["ports"] = [dict(target=8443,published="8443",host_ip="127.0.0.1",protocol="tcp")]
    gateway["volumes"] = [dict(type="bind",source=str(base/"Caddyfile.codespaces"),
                               target="/etc/caddy/Caddyfile",read_only=True)]
    services["broker"].pop("ports",None)
    backend = services["backend"]
    backend["environment"]["MQTT_CA_FILE"] = "/run/demo-ca.pem"
    backend["environment"]["JAVA_TOOL_OPTIONS"] = "-Xms64m -Xmx384m -XX:MaxMetaspaceSize=192m"
    backend["volumes"].append(dict(type="bind",source=str(base/".private/ca.pem"),
                                   target="/run/demo-ca.pem",read_only=True))
    for service in services.values():
        for volume in service.get("volumes",[]):
            if volume["type"] == "volume":
                name = volume["source"]
                if name not in {"pgdata","mqttdata","files","models"}:
                    raise ValueError("Unexpected volume in base deployment")
                volume.pop("volume", None)
                volume.update(type="bind",source=str(base/".data"/name))
    return config


def certificates():
    folder = PRIVATE/"broker"
    if (folder/"privkey.pem").exists():
        if not (PRIVATE/"ca.pem").is_file():
            raise ValueError("Existing MQTT certificate has no matching CA")
        return
    folder.mkdir(mode=0o700,exist_ok=True)
    host = server.config()["MQTT_HOST"]
    with tempfile.TemporaryDirectory(dir=PRIVATE) as work:
        tmp = Path(work)
        def run(*args):
            subprocess.run(["openssl",*args],cwd=tmp,check=True,capture_output=True)
        run("req","-x509","-newkey","rsa:3072","-nodes","-days","90",
            "-keyout","ca.key","-out","ca.pem","-subj","/CN=Family Health Demo Root",
            "-addext","basicConstraints=critical,CA:TRUE",
            "-addext","keyUsage=critical,keyCertSign,cRLSign")
        run("req","-newkey","rsa:3072","-nodes","-keyout","broker.key",
            "-out","broker.csr","-subj","/CN="+host)
        (tmp/"extensions").write_text("subjectAltName=DNS:"+host+
            "\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment"+
            "\nextendedKeyUsage=serverAuth\n")
        run("x509","-req","-in","broker.csr","-CA","ca.pem","-CAkey","ca.key",
            "-CAcreateserial","-days","30","-extfile","extensions","-out","broker.pem")
        run("verify","-CAfile","ca.pem","-verify_hostname",host,"broker.pem")
        server.store(PRIVATE/"ca.pem",(tmp/"ca.pem").read_bytes())
        (PRIVATE/"ca.pem").chmod(0o644)
        os.chown(folder,1883,1883)
        server.store(folder/"fullchain.pem",(tmp/"broker.pem").read_bytes()+
                     (tmp/"ca.pem").read_bytes(),1883)
        server.store(folder/"privkey.pem",(tmp/"broker.key").read_bytes(),1883)


def initialize():
    host = api_host()
    if not ENV.exists():
        env = dict(API_HOST=host,MQTT_HOST="broker.family-demo.test",BIND_IP="127.0.0.1")
        env.update({name:secrets.token_urlsafe(32) for name in server.SECRETS})
        server.store(ENV,"".join(k+"="+v+"\n" for k,v in env.items()).encode())
    env = server.config()
    if env["API_HOST"] != host:
        raise ValueError("This configuration belongs to another Codespace")
    for name,uid in (("pgdata",999),("mqttdata",1883),("files",10001),("models",0)):
        path = BASE/".data"/name
        if path.is_symlink() or not path.resolve().is_relative_to((BASE/".data").resolve()):
            raise ValueError("Unexpected data directory")
        path.mkdir(parents=True,mode=0o700,exist_ok=True)
        os.chown(path,uid,uid)
    certificates()
    if not (PRIVATE/"push/push.properties").exists():
        server.configure_push(disable=True)
    clean = {k:v for k,v in os.environ.items() if k in ("PATH","HOME","LANG")}
    raw = subprocess.check_output(["docker","compose","--env-file",str(ENV),
        "-f",str(BASE/"compose.yaml"),"config","--format","json"],cwd=BASE,env=clean,text=True)
    server.store(COMPOSE,json.dumps(adapt(json.loads(raw),BASE),indent=2).encode())
    print("Initialized demo. External API hostname",host)


def synthetic_serial(serial):
    if not re.fullmatch(r"DEMO-SYNTHETIC-[A-Za-z0-9][A-Za-z0-9_-]{0,63}",serial):
        raise ValueError("Use a dedicated DEMO-SYNTHETIC- serial for simulated measurements")
    return serial


def simulator_args(serial):
    serial = synthetic_serial(serial)
    folder = PRIVATE/"devices"
    path = folder/(serial+".json")
    if folder.is_symlink() or not folder.resolve().is_relative_to(PRIVATE.resolve()) or path.is_symlink():
        raise ValueError("Unexpected simulator enrollment path")
    def validate():
        if not path.is_file() or path.stat().st_size > 16384:
            raise ValueError("Expected a private simulator enrollment file")
        data = json.loads(path.read_bytes())
        device = str(uuid.UUID(data["device_id"]))
        sim = data["simulator_config"]
        if (data["serial_number"] != serial or data["device_id"] != device or
                data["mqtt_username"] != device or
                not re.fullmatch(r"[A-Za-z0-9_-]{43}",data["mqtt_password"]) or
                sim != dict(broker_uri="ssl://"+server.config()["MQTT_HOST"]+":8883",
                            device_id=device,mqtt_password=data["mqtt_password"],ca_file="/run/demo-ca.pem")):
            raise ValueError("Simulator credentials do not match this private demo deployment")
        return device
    if path.exists():
        validate()  # Reject foreign credentials before changing broker accounts.
    server.provision(serial)
    device = validate()
    return ["run","--rm","--no-deps","--name","family-health-demo-sim-"+device,
            "--entrypoint","java","-v",str(folder)+":/run/demo-devices:ro","backend",
            "-Xms32m","-Xmx128m","-Dloader.main=vn.familyhealth.simulator.DeviceSimulator",
            "-cp","/app/backend.jar","org.springframework.boot.loader.launch.PropertiesLauncher",
            "/run/demo-devices/"+serial+".json"]


def main():
    if platform.system() != "Linux" or platform.machine() != "x86_64" or os.geteuid() != 0:
        raise SystemExit("Use sudo -E python3 demo.py inside a Linux x64 Codespace")
    import fcntl
    os.chdir(BASE)
    os.umask(0o077)
    PRIVATE.mkdir(mode=0o700,exist_ok=True)
    lock = (PRIVATE/"operator.lock").open("a")
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    for name in ("init","up","check","ps","stop"):
        sub.add_parser(name)
    sub.add_parser("device").add_argument("serial")
    sub.add_parser("simulator").add_argument("serial")
    args = parser.parse_args()
    api_host()
    server.compose = compose
    if args.action == "init":
        initialize()
    elif args.action == "up":
        initialize()
        env = server.config()
        if not (PRIVATE/"broker/passwd").exists():
            server.password_entry("backend-service",env["MQTT_PASSWORD"])
        compose("up","-d","--build")
        server.ready()
        print("API hostname",env["API_HOST"])
    elif args.action == "check":
        server.ready()
        print("Backend, AI and model checks passed. External HTTPS still needs verification.")
    elif args.action == "device":
        server.provision(args.serial)
    elif args.action == "simulator":
        serial = synthetic_serial(args.serial)
        with (PRIVATE/("simulator-"+serial+".lock")).open("a") as device_lock:
            fcntl.flock(device_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            server.ready()
            command = simulator_args(serial)
            # A long-running simulator must not block other operator commands.
            fcntl.flock(lock,fcntl.LOCK_UN)
            print("Synthetic device only. Use a test profile; stop monitoring in the app before Ctrl+C.",flush=True)
            try:
                compose(*command)
            except KeyboardInterrupt:
                print("Simulator interrupted. Measurements were synthetic.")
    else:
        compose(args.action)


if __name__ == "__main__":
    main()
