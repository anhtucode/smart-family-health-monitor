"""Check public-config extraction and Android native/Dart consistency, without an SDK."""
import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
import firebase_public as public

ROOT=Path(__file__).resolve().parents[1]
OPTIONS={'FIREBASE_APP_ID':'1:123456789012:android:0123456789abcdef0123456789abcdef',
         'FIREBASE_API_KEY':'AIza'+'A'*35,'FIREBASE_PROJECT_ID':'family-health-synthetic',
         'FIREBASE_MESSAGING_SENDER_ID':'123456789012'}


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'.runtime')
        self.root=Path(self.temp.name)
        if not self.root.resolve().is_relative_to((ROOT/'.runtime').resolve()):raise RuntimeError('Test cleanup path escaped the project runtime')
        self.addCleanup(self.temp.cleanup)

    def load(self,value):
        path=self.root/'public.json';path.write_text(json.dumps(value),encoding='utf-8')
        return public.load_config(path)

    def test_same_public_values_reach_native_background_resources_and_dart(self):
        values=self.load(OPTIONS);files=public.write_config(self.root,values)
        native={e.attrib['name']:e.text for e in ET.parse(self.root/files[0]).getroot()}
        self.assertEqual(native,{name:OPTIONS[key] for key,name in public.NATIVE_NAMES.items()})
        definitions=json.loads((self.root/'firebase-dart-defines.json').read_text(encoding='utf-8'))
        self.assertEqual(definitions,{'ENABLE_ANDROID_PUSH':'true',**OPTIONS})
        keep=ET.parse(self.root/files[1]).getroot().attrib['{http://schemas.android.com/tools}keep']
        self.assertTrue(all('@string/'+name in keep for name in native))

    def test_private_credentials_and_unknown_options_never_become_app_assets(self):
        for value in ({'type':'service_account','private_key':'not-a-real-key'},dict(OPTIONS,private_key='not-a-real-key'),dict(OPTIONS,AI_SERVICE_KEY='not-a-real-key')):
            with self.assertRaises(RuntimeError):self.load(value)
        self.assertFalse((self.root/'android').exists())

    def test_inconsistent_project_identifiers_are_rejected(self):
        for value in (dict(OPTIONS,FIREBASE_APP_ID='1:987654321000:android:0123456789abcdef'),dict(OPTIONS,FIREBASE_API_KEY='<replace>'),dict(OPTIONS,FIREBASE_PROJECT_ID='x/../../secret')):
            with self.assertRaises(RuntimeError):self.load(value)

    def test_disabled_build_writes_no_firebase_configuration(self):
        self.assertIsNone(public.load_config(None));self.assertIsNone(public.fingerprint(None))
        self.assertEqual(public.write_config(self.root,None),[])
        self.assertFalse((self.root/'android').exists())


if __name__=='__main__':unittest.main()
