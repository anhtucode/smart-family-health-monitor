import argparse
import unittest
from unittest.mock import patch
import windows_server_release as server


class ServerConfigChecks(unittest.TestCase):
    def test_canonical_origins(self):
        for before, after in [
            ("https://API.EXAMPLE.ORG:443/", "https://api.example.org"),
            ("https://localhost:8443", "https://localhost:8443"),
            ("https://[::1]:8443/", "https://[::1]:8443"),
            ("https://127.0.0.1:443", "https://127.0.0.1"),
        ]:
            self.assertEqual(server.origin(before),after)

    def test_reject_ambiguous_and_credential_urls(self):
        for value in ["http://api.example.org","https://u:p@api.example.org",
            "https://@api.example.org","https://api.example.org/path",
            "https://api.example.org?","https://api.example.org#",
            "https://api.example.org:0","https://api.example.org:65536",
            "https://api.example.org\n","https://api.example.org\\evil",
            "https://%61pi.example.org","https://","https://[not-ip]"]:
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                server.origin(value)

    def test_public_ca_is_default_and_lab_ca_is_explicit(self):
        with patch.object(server.win,"windows_push_definitions",return_value=[]):
            self.assertEqual(server.definitions("https://api.example.org",False),
                             ["API_BASE_URL=https://api.example.org"])
            self.assertEqual(server.definitions("https://localhost:8443",True),
                             ["API_BASE_URL=https://localhost:8443","API_CA_ASSET=assets/local-ca.pem"])


if __name__ == "__main__":
    unittest.main()
