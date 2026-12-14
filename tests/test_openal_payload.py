import hashlib
import json
from pathlib import Path
import sys
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

from openal_payload import DLL_NAME, REVISION, VERSION, validate_image  # noqa: E402


class OpenALPayloadTests(unittest.TestCase):
    def setUp(self):
        self.dll = ROOT / 'switch/wine/drive_c/openal-soft' / DLL_NAME
        self.packed = ROOT / 'compressed/switch/wine/drive_c/openal-soft' / f'{DLL_NAME}.z'
        self.manifest = json.loads((ROOT / 'switch/wine/horizon-dlls/manifest.json').read_text())
        self.entry = next(
            item for item in self.manifest['files']
            if item['path'] == 'drive_c/openal-soft' and item['name'] == DLL_NAME
        )

    def test_i386_dll_and_openal_exports(self):
        validate_image(self.dll)
        self.assertFalse((self.dll.parent / 'alsoft.ini').exists())

    def test_manifest_and_compressed_copy_match_the_dll(self):
        data = self.dll.read_bytes()
        pin = hashlib.sha256(f'OpenAL Soft {VERSION} i386 WinMM'.encode())
        for name in ('tools/build-openal.py', 'tools/openal_payload.py', 'LICENSES/VKD3D-Proton-LGPL-2.1.txt'):
            path = ROOT / name
            pin.update(path.name.encode() + bytes([0]) + path.read_bytes())
        self.assertEqual(self.entry['arch'], 'i386')
        self.assertEqual(self.entry['source']['repo'], 'kcat/openal-soft')
        self.assertEqual(self.entry['source']['commit'], REVISION)
        self.assertEqual(self.entry['source']['version'], VERSION)
        self.assertEqual(self.entry['source']['pin'], pin.hexdigest()[:16])
        self.assertEqual(self.entry['license'], 'LGPL-2.0-or-later')
        self.assertEqual(self.entry['size'], len(data))
        self.assertEqual(self.entry['sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(zlib.decompress(self.packed.read_bytes()), data)
        compressed = self.entry['compressed']
        packed_data = self.packed.read_bytes()
        self.assertEqual(compressed['size'], len(packed_data))
        self.assertEqual(compressed['sha256'], hashlib.sha256(packed_data).hexdigest())

    def test_requested_license_text_is_present_and_no_ini_is_shipped(self):
        license_text = (ROOT / 'LICENSES/OpenAL-LGPL-2.1.txt').read_text()
        self.assertIn('GNU LESSER GENERAL PUBLIC LICENSE', license_text)
        self.assertIn('Version 2.1, February 1999', license_text)
        self.assertNotIn('alsoft.ini', [p.name.lower() for p in self.dll.parent.iterdir()])
        self.assertIn('openal-soft-i386', self.manifest['licenses'])
        self.assertIn('OpenAL-LGPL-2.1', self.manifest['licenses']['openal-soft-i386'])


if __name__ == '__main__':
    unittest.main()
