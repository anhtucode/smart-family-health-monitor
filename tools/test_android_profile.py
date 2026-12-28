"""Check Android URL validation, TLS policy and reuse of Flutter-generated properties."""
import argparse
from pathlib import Path
import tempfile
import unittest

import android_profile as config


class AndroidProfileChecks(unittest.TestCase):
    def test_https_origins_normalize(self):
        for value,expected in (("https://API.example.test:443/","https://api.example.test"),
                               ("https://127.0.0.1:8443","https://127.0.0.1:8443"),
                               ("https://[::1]:8443/","https://[::1]:8443")):
            with self.subTest(value=value):
                self.assertEqual(config.origin(value),expected)

    def test_unsafe_origins_rejected(self):
        for value in ("http://api.example.test","https://user:password@api.example.test",
                      "https://api.example.test/path","https://api.example.test?token=secret",
                      "https://api.example.test#fragment","https://api.example.test\\evil",
                      "https://api.example.test\n","https://api.example.test:0",
                      "https://api.example.test:65536","https://-bad.example.test"):
            with self.subTest(value=value),self.assertRaises(argparse.ArgumentTypeError):
                config.origin(value)

    def test_local_keeps_project_ca_and_existing_filename(self):
        settings = config.profile()
        self.assertIn("API_CA_ASSET=assets/local-ca.pem",config.definitions(settings))
        self.assertEqual(config.output_names(settings)[0],"FamilyHealth-debug.apk")

    def test_server_does_not_inherit_local_ca(self):
        settings = config.profile("https://api.example.test")
        command = config.build_command(Path("project"),Path("snapshot"),False,settings)
        self.assertIn("--dart-define=API_BASE_URL=https://api.example.test",command)
        self.assertFalse(any("API_CA_ASSET=" in argument for argument in command))
        self.assertNotEqual(config.output_names(settings)[0],config.output_names(config.profile())[0])
        self.assertIn("API_CA_ASSET=assets/local-ca.pem",
                      config.definitions(config.profile("https://localhost:8443",True)))

    def test_verification_artifact_does_not_replace_deployment_artifacts(self):
        settings = config.profile("https://localhost:8443",verification_only=True)
        self.assertEqual(config.output_names(settings)[0],"FamilyHealth-server-build-check.apk")
        self.assertNotEqual(config.output_names(settings),config.output_names(config.profile()))
        self.assertNotEqual(config.output_names(settings),config.output_names(config.profile("https://localhost:8443")))
        with self.assertRaises(ValueError):
            config.profile(verification_only=True)

    def test_flutter_property_rewrite_preserves_toolchain_validation(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            path = folder/"local.properties"
            sdk,flutter = folder/"sdk",folder/"flutter"
            initial = "sdk.dir="+sdk.as_posix()+"\nflutter.sdk="+flutter.as_posix()+"\n"
            path.write_text(initial,encoding="utf-8")
            config.local_properties(path,sdk,flutter)
            path.write_text(initial+"flutter.buildMode=debug\nflutter.versionName=0.1.0\nflutter.versionCode=1\n",encoding="utf-8")
            config.local_properties(path,sdk,flutter,built=True)
            path.write_text(initial.replace(sdk.as_posix(),(folder/"other-sdk").as_posix()),encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"paths changed"):
                config.local_properties(path,sdk,flutter)


if __name__ == "__main__":
    unittest.main()
