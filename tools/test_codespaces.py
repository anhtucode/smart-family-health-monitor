"""Check cloud isolation and reject accidental cross-Codespace configuration reuse."""
import copy
import os
import json
from pathlib import Path
import sys
import tempfile
import unittest
import uuid
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"infrastructure/vps"),str(ROOT/"infrastructure/codespaces")]
import demo


class CodespacesChecks(unittest.TestCase):
    def test_hostname_comes_from_codespace_environment(self):
        with patch.dict(os.environ, {"CODESPACES":"true","CODESPACE_NAME":"demo-blue-123",
                                     "GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN":"app.github.dev"},clear=True):
            self.assertEqual(demo.api_host(),"demo-blue-123-8443.app.github.dev")
        with patch.dict(os.environ,{},clear=True), self.assertRaises(ValueError):
            demo.api_host()

    def test_malformed_host_is_rejected(self):
        for name,domain in (("../demo","app.github.dev"),("demo","evil.test/path"),
                            ("demo",""),("","app.github.dev"),("x"*64,"app.github.dev")):
            with self.subTest(name=name,domain=domain),patch.dict(os.environ,
                    {"CODESPACES":"true","CODESPACE_NAME":name,
                     "GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN":domain},clear=True),self.assertRaises(ValueError):
                demo.api_host()

    def fixture(self):
        return {"name":"family-health","networks":{"default":{"name":"family-health_default"}},
            "volumes":{"pgdata":{}},"services":{
                "gateway":{"ports":[{"published":"443"}],"volumes":[{"target":"/etc/tls"}]},
                "broker":{"ports":[{"published":"8883"}],"volumes":[]},
                "database":{"volumes":[{"type":"volume","source":"pgdata",
                                         "target":"/var/lib/postgresql/data","volume":{}}]},
                "backend":{"environment":{},"volumes":[]}}}

    def test_gateway_only_and_private_database_persisted_in_workspace(self):
        original = self.fixture()
        actual = demo.adapt(copy.deepcopy(original),Path("/workspaces/demo"))
        self.assertNotIn("ports",actual["services"]["broker"])
        self.assertEqual(actual["services"]["gateway"]["ports"],
                         [{"target":8443,"published":"8443","host_ip":"127.0.0.1","protocol":"tcp"}])
        volume = actual["services"]["database"]["volumes"][0]
        self.assertEqual(Path(volume["source"]),Path("/workspaces/demo/.data/pgdata"))
        self.assertEqual(volume["type"],"bind")
        self.assertNotIn("volume",volume)
        self.assertNotIn("volumes",actual)
        self.assertEqual(original["services"]["gateway"]["ports"][0]["published"],"443")

    def test_unknown_named_volume_is_rejected(self):
        config = self.fixture()
        config["services"]["database"]["volumes"][0]["source"] = "../private"
        with self.assertRaisesRegex(ValueError,"Unexpected volume"):
            demo.adapt(config,Path("/workspaces/demo"))

    def test_operator_does_not_inherit_github_token(self):
        with patch.dict(os.environ,{"PATH":"bin","HOME":"home","LANG":"C",
                                     "GITHUB_TOKEN":"must-not-forward","API_HOST":"must-not-forward"},clear=True), \
                patch.object(demo.subprocess,"run") as run:
            demo.compose("ps")
            self.assertEqual(run.call_args.kwargs["env"],{"PATH":"bin","HOME":"home","LANG":"C"})

    def test_foreign_codespace_env_is_not_overwritten(self):
        with patch.object(demo,"api_host",return_value="new-8443.app.github.dev"), \
                patch.object(demo.ENV.__class__,"exists",return_value=True), \
                patch.object(demo.server,"config",return_value={"API_HOST":"old-8443.app.github.dev"}), \
                patch.object(demo.server,"store") as store:
            with self.assertRaisesRegex(ValueError,"another Codespace"):
                demo.initialize()
            store.assert_not_called()

    def enrollment(self,serial):
        device = str(uuid.uuid4())
        secret = "s"*43
        return dict(device_id=device,serial_number=serial,mqtt_username=device,mqtt_password=secret,
                    simulator_config=dict(device_id=device,mqtt_password=secret,
                                          broker_uri="ssl://broker.family-demo.test:8883",ca_file="/run/demo-ca.pem"))

    def test_simulator_uses_private_file_and_does_not_put_credentials_in_arguments(self):
        with tempfile.TemporaryDirectory() as temporary:
            private = Path(temporary)
            (private/"devices").mkdir()
            serial = "DEMO-SYNTHETIC-01"
            data = self.enrollment(serial)
            (private/"devices"/(serial+".json")).write_text(json.dumps(data),encoding="utf-8")
            with patch.object(demo,"PRIVATE",private),patch.object(demo.server,"provision") as provision, \
                    patch.object(demo.server,"config",return_value={"MQTT_HOST":"broker.family-demo.test"}):
                command = demo.simulator_args(serial)
                provision.assert_called_once_with(serial)
            self.assertIn("-Dloader.main=vn.familyhealth.simulator.DeviceSimulator",command)
            self.assertIn(str(private/"devices")+":/run/demo-devices:ro",command)
            self.assertEqual(command[-1],"/run/demo-devices/"+serial+".json")
            self.assertNotIn(data["mqtt_password"]," ".join(command))
            self.assertIn("family-health-demo-sim-"+data["device_id"],command)

    def test_simulator_rejects_real_or_unsafe_serial_before_provision(self):
        for serial in ("ESP32-01","../DEMO-SYNTHETIC-01","DEMO-SYNTHETIC-","DEMO-SYNTHETIC-"+"x"*80):
            with self.subTest(serial=serial),patch.object(demo.server,"provision") as provision:
                with self.assertRaises(ValueError):
                    demo.simulator_args(serial)
                provision.assert_not_called()

    def test_simulator_rejects_foreign_broker_ca_and_identity_before_enrollment(self):
        with tempfile.TemporaryDirectory() as temporary:
            private = Path(temporary)
            (private/"devices").mkdir()
            serial = "DEMO-SYNTHETIC-02"
            for field,value in (("broker_uri","ssl://other.example.test:8883"),
                                ("ca_file","/run/other-ca.pem"),("device_id",str(uuid.uuid4())),
                                ("mqtt_password","different"*6)):
                data = self.enrollment(serial)
                data["simulator_config"][field] = value
                (private/"devices"/(serial+".json")).write_text(json.dumps(data),encoding="utf-8")
                with self.subTest(field=field),patch.object(demo,"PRIVATE",private), \
                        patch.object(demo.server,"provision") as provision, \
                        patch.object(demo.server,"config",return_value={"MQTT_HOST":"broker.family-demo.test"}):
                    with self.assertRaisesRegex(ValueError,"do not match"):
                        demo.simulator_args(serial)
                    provision.assert_not_called()

    def test_simulator_can_provision_a_new_dedicated_device(self):
        with tempfile.TemporaryDirectory() as temporary:
            private = Path(temporary)
            (private/"devices").mkdir()
            serial = "DEMO-SYNTHETIC-03"
            def provision(value):
                self.assertEqual(value,serial)
                (private/"devices"/(serial+".json")).write_text(json.dumps(self.enrollment(serial)),encoding="utf-8")
            with patch.object(demo,"PRIVATE",private),patch.object(demo.server,"provision",side_effect=provision), \
                    patch.object(demo.server,"config",return_value={"MQTT_HOST":"broker.family-demo.test"}):
                self.assertIn("backend",demo.simulator_args(serial))


if __name__ == "__main__":
    unittest.main()
