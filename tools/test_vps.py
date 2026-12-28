"""Offline deployment checks. Docker calls are simulated, mosquitto_passwd runs on Windows."""
import contextlib
import io
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

import local_mqtt

ROOT = Path(__file__).resolve().parents[1]
VPS = ROOT / "infrastructure/vps"
sys.path[:0] = [str(VPS), str(VPS / "ai")]
import deploy
import bootstrap


class ModelChecks(unittest.TestCase):
    def test_fresh_and_cached(self):
        registry = {}
        expected = {source: sha for source, kind, sha in bootstrap.MODELS}
        writes = []

        def api(path, data=None):
            if path == "tags":
                return {"models": [{"name": k, "digest": "sha256:" + v} for k, v in registry.items()]}
            writes.append(path)
            if path == "pull":
                registry[data["model"]] = expected[data["model"]]
            elif path == "copy":
                registry[data["destination"]] = registry[data["source"]]
            else:
                self.fail("Unexpected Ollama action")

        with patch.object(bootstrap, "api", api):
            bootstrap.prepare()
            bootstrap.prepare()
            bootstrap.prepare(True)
        self.assertEqual(writes, ["pull", "copy", "pull", "copy"])

    def test_mismatch_stops_before_copy(self):
        source, _, _ = bootstrap.MODELS[0]
        with patch.object(bootstrap, "tags", return_value={source: "0" * 64}), patch.object(bootstrap, "api") as api:
            with self.assertRaisesRegex(RuntimeError, "digest changed"):
                bootstrap.prepare()
            api.assert_not_called()

    def test_read_only_never_pulls(self):
        with patch.object(bootstrap, "tags", return_value={}), patch.object(bootstrap, "api") as api:
            with self.assertRaisesRegex(RuntimeError, "Missing"):
                bootstrap.prepare(True)
            api.assert_not_called()


class OperatorChecks(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(dir=ROOT / ".runtime/local-stack")
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        (self.base / "broker").mkdir()
        for name, value in (("PRIVATE", self.base), ("DOTENV", self.base / ".env")):
            self.enterContext(patch.object(deploy, name, value))
        for name in ("chown", "fchown"):
            self.enterContext(patch.object(os, name, create=True))
        self.env = {"API_HOST": "api.example.test", "MQTT_HOST": "mqtt.example.test", "BIND_IP": "127.0.0.1"}
        self.env.update({name: secrets.token_urlsafe(32) for name in deploy.SECRETS})

    def push_inputs(self):
        fcm, wns = self.base / "google.json", self.base / "azure.json"
        fcm.write_text(json.dumps(dict(type="service_account", project_id="demo-project",
            token_uri="https://oauth2.googleapis.com/token", client_email="test@demo.iam.gserviceaccount.com",
            private_key="-----BEGIN PRIVATE KEY-----\nZmFrZQ==\n-----END PRIVATE KEY-----\n")))
        wns.write_text(json.dumps(dict(tenant_id=str(uuid.uuid4()), app_id=str(uuid.uuid4()),
                                      client_secret="fake-for-test~.123")))
        return fcm, wns

    def test_push_selection_and_rotation(self):
        folder = self.base / "push"
        props = folder / "push.properties"
        fcm, wns = self.push_inputs()
        deploy.configure_push(disable=True)
        initial = props.read_text()
        self.assertEqual(initial, "app.push.fcm.enabled=false\napp.push.wns.enabled=false\n")
        deploy.configure_push(fcm, wns)
        self.assertIn("app.push.wns.client-secret=fake-for-test~.123", props.read_text())
        self.assertIn("app.push.wns.enabled=true", props.read_text())
        self.assertIn("app.push.fcm.enabled=true", props.read_text())
        old, = folder.glob("fcm-*.json")
        self.assertIn("/run/family-push/" + old.name, props.read_text())
        self.assertEqual(json.loads(old.read_text()), json.loads(fcm.read_text()))
        deploy.configure_push(fcm=fcm)
        self.assertFalse(old.exists())
        self.assertIn("app.push.wns.enabled=false", props.read_text())
        self.assertNotIn("client-secret", props.read_text())
        deploy.configure_push(wns=wns)
        self.assertEqual(list(folder.glob("*.json")), [])
        self.assertIn("app.push.fcm.enabled=false", props.read_text())
        deploy.configure_push(disable=True)
        self.assertEqual(initial, props.read_text())

    def test_bad_push_inputs_preserve_selection(self):
        fcm, wns = self.push_inputs()
        deploy.configure_push(fcm=fcm)
        folder = self.base / "push"
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        credentials = json.loads(wns.read_text())
        for bad in ("fake\nadmin=true", "${PATH}", "fake\\", "", "fake\n"):
            wns.write_text(json.dumps(dict(credentials, client_secret=bad)))
            with self.assertRaisesRegex(ValueError, "^Invalid WNS credential fields$"):
                deploy.configure_push(fcm, wns)
        fcm.write_text(fcm.read_text().replace("oauth2.googleapis.com", "example.test"))
        for args in ({}, dict(fcm=fcm), dict(wns=wns, disable=True)):
            with self.assertRaises(ValueError):
                deploy.configure_push(**args)
        self.assertEqual(before, {p.name: p.read_bytes() for p in folder.iterdir()})

    def test_push_revision_without_inline_credentials(self):
        _, wns = self.push_inputs()
        deploy.configure_push(wns=wns)
        with patch.object(deploy.subprocess, "run") as run:
            deploy.compose("up", "-d")
            self.assertTrue(run.call_args.kwargs["env"]["PUSH_REVISION"].isdigit())
            self.assertNotIn("fake-for-test", str(run.call_args))

    def test_config_and_invalid_bind(self):
        for ip in ("127.0.0.1", "0.0.0.0", "192.168.1.1"):
            self.env["BIND_IP"] = ip
            deploy.DOTENV.write_text("".join(f"{k}={v}\n" for k, v in self.env.items()))
            if ip.startswith("192"):
                with self.assertRaises(ValueError):
                    deploy.config()
            else:
                self.assertEqual(deploy.config(), self.env)

    def test_invalid_serial_never_invokes_backend(self):
        with patch.object(deploy, "compose") as command:
            for name in ("../a", "A/B", "--flag", "x\nx"):
                with self.assertRaises(ValueError):
                    deploy.provision(name)
            command.assert_not_called()

    def test_recovery_and_device_acl_passwords(self):
        local_mqtt.verify_binary()
        device = str(uuid.uuid4())
        secret = secrets.token_urlsafe(32)
        folder = self.base / "devices"
        folder.mkdir()
        (folder / "DEV-1.json").write_text(json.dumps(dict(serial_number="DEV-1", device_id=device,
                                              mqtt_username=device, mqtt_password=secret)))
        reloads = []

        def compose(*args):
            if args[0] == "kill":
                self.assertEqual(args[1:], ("-s", "SIGHUP", "broker"))
                reloads.append(True)
                return
            self.assertEqual(args[-4:], ("mosquitto_passwd", "broker", "-U", "/staging/entry"))
            entry = Path(args[args.index("-v") + 1].removesuffix(":/staging")) / "entry"
            local_mqtt.run(["mosquitto_passwd.exe", "-U", str(entry)])

        with contextlib.redirect_stdout(io.StringIO()), patch.object(deploy, "compose", compose):
            deploy.password_entry("backend-service", self.env["MQTT_PASSWORD"])
            deploy.provision("DEV-1")
            deploy.provision("DEV-1")
        result = (self.base / "broker/passwd").read_text()
        self.assertTrue(secret not in result and self.env["MQTT_PASSWORD"] not in result)
        self.assertEqual([line.split(":")[0] for line in result.splitlines()], ["backend-service", device])
        self.assertEqual(len(reloads), 2)

    def test_bad_hash_does_not_overwrite(self):
        target = self.base / "broker/passwd"
        target.write_bytes(b"existing\n")
        with patch.object(deploy, "compose"):
            with self.assertRaisesRegex(RuntimeError, "conversion failed"):
                deploy.password_entry("backend-service", self.env["MQTT_PASSWORD"])
        self.assertEqual(target.read_bytes(), b"existing\n")


if __name__ == "__main__":
    unittest.main()
