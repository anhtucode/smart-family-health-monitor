"""Meaningful input validation cases for the offline NVS provisioning boundary."""
import json
from pathlib import Path
import re
import subprocess
import os
import hashlib
from datetime import datetime, timezone
import uuid
import unittest
from prepare_firmware import ROOT, unique_pairs, validate

class ConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bundle=ROOT/'.tools/firmware-venv/Lib/site-packages/certifi/cacert.pem'
        cls.ca=re.search(r'-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----',bundle.read_text(),re.S)[0]+'\n'
    def config(self):
        return {'device_id':'11111111-1111-4111-8111-111111111111','wifi_ssid':'TEST-NO-REAL-WIFI','wifi_password':'synthetic-password','mqtt_host':'localhost','mqtt_password':'synthetic-mqtt-password-32-characters','ca_cert':self.ca}
    def test_defaults_match_firmware_and_partition(self):
        data=validate(self.config());self.assertEqual((data['sda'],data['scl'],data['mqtt_port'],data['contact_ir_min']),(21,22,8883,50000))
    def test_unknown_and_duplicate_keys(self):
        with self.assertRaises(ValueError):validate(dict(self.config(),disable_tls=True))
        with self.assertRaises(ValueError):json.loads('{"sda":21,"sda":22}',object_pairs_hook=unique_pairs)
    def test_untrusted_or_malformed_ca(self):
        with self.assertRaises(Exception):validate(dict(self.config(),ca_cert='x'*100))
    def test_host_cannot_include_credentials_or_uri(self):
        for host in ('mqtt://localhost','user@localhost','localhost:8883','localhost/secret','a\nb'):
            with self.subTest(host=host),self.assertRaises(ValueError):validate(dict(self.config(),mqtt_host=host))
    def test_utf8_wifi_byte_limit_and_embedded_nul(self):
        with self.assertRaises(ValueError):validate(dict(self.config(),wifi_ssid='ệ'*11))
        with self.assertRaises(ValueError):validate(dict(self.config(),wifi_password='pass\0word'))
    def test_flash_uart_pins_and_shared_pins_refused(self):
        for sda,scl in ((6,22),(1,22),(34,22),(22,22)):
            with self.subTest(pins=(sda,scl)),self.assertRaises(ValueError):validate(dict(self.config(),sda=sda,scl=scl))
    def test_integer_bounds_and_boolean_refused(self):
        for extra in ({'mqtt_port':0},{'contact_ir_min':262144},{'sda':True},{'mqtt_port':8883.0}):
            with self.subTest(extra=extra),self.assertRaises(ValueError):validate(dict(self.config(),**extra))
    def test_template_and_missing_password_are_not_credentials(self):
        with self.assertRaises(ValueError):validate(json.loads((ROOT/'docs/firmware-config.example.json').read_text()))
        data=self.config();del data['mqtt_password']
        with self.assertRaises(ValueError):validate(data)
    def test_nvs_generator_creates_private_24k_image_without_hardware(self):
        # All values are synthetic; the CA is public. No account or sensor is used.
        config=ROOT/'.runtime'/('firmware-test-config-'+str(uuid.uuid4())+'.json')
        config.write_text(json.dumps(self.config()),encoding='utf-8')
        result=subprocess.run(['powershell.exe','-NoProfile','-File',str(ROOT/'scripts/prepare-firmware.ps1'),'-ConfigFile',str(config)],cwd=ROOT,capture_output=True,text=True,check=True)
        output=Path(next(line.removeprefix('Private firmware configuration: ') for line in result.stdout.splitlines() if line.startswith('Private firmware configuration: '))).resolve()
        self.assertTrue(output.is_relative_to((ROOT/'.runtime/firmware-provisioning').resolve()))
        self.assertEqual((output/'nvs.bin').stat().st_size,0x6000)
        env=dict(os.environ,FIRMWARE_TEST_NVS_DIR=str(output))
        command="$a=Get-Acl -LiteralPath $env:FIRMWARE_TEST_NVS_DIR; @{protected=$a.AreAccessRulesProtected;owner=$a.GetOwner([Security.Principal.SecurityIdentifier]).Value;rules=@($a.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]) | ForEach-Object { $_.IdentityReference.Value })} | ConvertTo-Json -Compress"
        acl=json.loads(subprocess.run(['powershell.exe','-NoProfile','-Command',command],capture_output=True,text=True,env=env,check=True).stdout)
        self.assertTrue(acl['protected']);self.assertEqual(set(acl['rules']),{acl['owner'],'S-1-5-18'})

if __name__=='__main__':
    program=unittest.main(exit=False)
    result=program.result
    if not result.wasSuccessful():raise SystemExit(1)
    sources=[ROOT/name for name in ('tools/prepare_firmware.py','tools/test_firmware_config.py','scripts/prepare-firmware.ps1','tools/bootstrap_firmware.ps1','docs/firmware-config.example.json')]
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'tests_passed':result.testsRun,'synthetic_nvs_image_generated':True,'nvs_bytes':0x6000,'private_directory_acl_verified':True,'physical_device_tested':False,'device_flashed':False,'sources':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}}
    (ROOT/'output/firmware-config-verification.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
